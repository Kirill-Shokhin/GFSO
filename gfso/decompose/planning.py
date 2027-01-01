"""Planning with no project: the plan authored, reviewed and refined as its own artifact (`artifact`), before anyone has
agreed to execute it.

The theory separates the plan from its execution: the plane {T, D, Dep, V} references no agent (§2.8), and a split may
be drafted and the battery run over the draft before any issue (§11.5). So the authoring runs on a graph of its own
in memory — built through the same FSM a project's would be, reviewed by the same Level-2 check — and leaves nothing
behind but the file. The customer reads it whole and either sends a note (a refine whose answer is what changed in
the plan, stated mechanically, and the review run again) or gives the go: a project built from the file as it stands.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
from dataclasses import asdict
from pathlib import Path
from typing import Optional

import gfso.decompose as _decompose
from gfso.config import ROOT_ID, agent_id, data_dir, signed_by_the_person
from gfso.core.types import Stage, TaskId
from gfso.critic import runner
from gfso.critic.passes import PASSES, passes_each
from gfso.decompose import artifact
from gfso.core.graph.review import at_contact, undecided_line
from gfso.decompose.build import build_graph_live
from gfso.decompose.extract import extract_spec
from gfso.decompose.goal_cuts import NOT_READ, UNADMITTED, GoalCuts
from gfso.decompose.producers import reported, with_producers
from gfso.engine import Engine
from gfso.llm import llm_factory

_REVIEW_KEYS = ("gate_passed", "l0l1_failures", "semantic_covered", "semantic_findings", "criteria_verdicts",
                "conflicts", "undecided_obligations", "residue")
#: …and of the record the review left: what the person's words were read to oblige, sentence by sentence — its go and its
#: next note are read over it, never the goal again (`runner.take_reading`)
_READING_KEYS = ("goal_reading", "goal_obligations")
#: the key of what is said of a plan's pins: read before the go, in its review; run over the base, in the go's answer
PINS = "pins_on_the_base"
#: the review's key for the criteria the request does not ask (`decompose.beyond_the_request`)
BEYOND = "beyond_the_request"
#: the key of an answer that says how the plan's checks stand to the command the person's words start the result by
#: (`his_command.told`)
HIS_COMMAND = "his_command"


def author(request: str, model: str, executor: str = "", depth: int = 1, review_model: str = "",
           progress=None, execution=None, ledger=None) -> str:
    """A plan file for `request`: authored by `model`, its fit estimated against `executor`'s session, reviewed. The file
    holds the plan as BUILT (`extract_spec`), the shape a refine and the go read back, its pins read by bash, nothing run
    (`PinsOnTheBase`) — those that cannot run on any work repaired, what stays said in its review."""
    e, llm, back = scratch(), _decompose.default_llm(model, execution=execution), _TakenBack(progress)
    pins, cuts, goal = _decompose.PinsOnTheBase(execution), _decompose.Cuts(), GoalCuts()
    try:
        with _booked(ledger, llm):
            res = _decompose.decompose_into(e, request, root_id=ROOT_ID, assignee=agent_id(), depth=depth, model=model,
                                            llm=llm, progress=back, executor=executor, pins=pins, cuts=cuts, goal=goal)
            spec = extract_spec(e, str(res.root_id))
            _decompose.heard_again(e, res.root_id, request, llm, cuts, spec, back)
            spec, lost = _produced(e, request, spec, cuts)
    except _decompose.Unadmitted as no:
        return unbuilt(request, no, model, executor, back)
    runner.keep_clauses_read(e, TaskId(str(res.root_id)), goal.clauses_read())
    review = _review(e, res.root_id, review_model or model, execution, ledger, beyond=beyond_said(spec, request, cuts=cuts),
                     pins=pins.review(spec), cuts=cuts)
    review = _with_reported(_answered_at_the_goal(review, goal, spec, review_model or model, execution, ledger), lost)
    return artifact.render(request, spec, _with_goal(cuts.into(back.into(review, spec), spec), goal, spec), executor=executor)


def unbuilt(request: str, no: "_decompose.Unadmitted", model: str, executor: str = "", back: "Optional[_TakenBack]" = None,
            review: Optional[dict] = None, notes: Optional[list] = None) -> str:
    """The plan file of a plan nothing was built of, `no`: written from the plan itself, every part and mapping of it, its kept
    criterion with the check that was tried. No review was made of it, and the file says so; `review`, the file's before it:
    what it left open and what it read of the person's words stand, and so does each sentence kept in a part."""
    was, cuts = review or {}, no.cuts.settled(no.spec)
    spec, lost = with_producers(artifact.filed(no.spec), cuts)
    still = [{"criterion": f["criterion"], "verdict": f["verdict"], "why": f["why"]} for f in no.goal.findings]
    owed = cuts.with_kept(ROOT_ID, cuts.held(ROOT_ID), [], list(was.get("undecided_obligations") or ()))
    said = {"by": model, NOT_READ: UNADMITTED, **{k: was[k] for k in _READING_KEYS if k in was}, **({"undecided_obligations": owed} if owed else {}),
            **({"criteria_verdicts": still} if still else {}),
            **({"semantic_covered": False, "semantic_findings": "\n".join(filter(None, [
                _found(still), *map(undecided_line, cuts.held(ROOT_ID))]))} if still or cuts.kept else {})}
    said = _with_reported(said, lost)
    return artifact.render(request, spec, _with_goal(cuts.into(back.into(said, spec) if back else said, spec), no.goal, spec), notes, executor)


def refine(text: str, note: str, model: str, review_model: str = "", progress=None, execution=None, ledger=None) -> str:
    """The plan file after the customer's `note`: one refine round over it with the note as its finding (`_refined`). Where the
    admission still refuses the plan for a criterion of its goal that is kept, the round ends there: the file is written from
    the plan, with the note's answer."""
    p = artifact.parse(text)
    # …ONE keeper for every authoring call of the round: the note's own round got the raw callback, and what it took back
    # never reached the file (critic over 1cfd354)
    back = _TakenBack(progress)
    notes = [*notes_of(p["notes"]), *([{"id": f"note{len(p['notes']) + 1}", "note": note, "his": signed_by_the_person(),
                                        # …what of the plan his agent was told to send back is no word of his
                                        **({"words": own} if (own := _decompose.own_words(note, p["review"], _the_plans_own(p))) != note else {})}]
                                      if note.strip() else [])]
    goal = GoalCuts(p["review"], notes, p["spec"])
    goal.found(p["review"].get("criteria_verdicts") or (), p["spec"])
    try:
        return _refined(p, note, notes, goal, model, review_model or model, back, execution, ledger)
    except _decompose.Unadmitted as no:
        what = ["what the round that read this note changed:", *changes(p["spec"], artifact.filed(no.spec)),
                f"NOT BUILT — {no}: the plan stands whole in this file, nothing of it reviewed"]
        return unbuilt(p["goal"], no, model, p["executor"], back, p["review"], _told(p["notes"], notes, note, model, what))


def _refined(p: dict, note: str, notes: list, goal: GoalCuts, model: str, review_model: str, back: "_TakenBack", execution, ledger) -> str:
    """`refine` of the file `p`: the answer being what the round changed (or that it changed nothing), the review run again
    over the result. `notes`: the file's and this one; `goal`, the record of its goal."""
    e, llm = scratch(), _decompose.default_llm(model, execution=execution)
    pins, cuts = _decompose.PinsOnTheBase(execution), _decompose.Cuts(p["review"], notes)
    sent, noted = ("\n\n".join(f"Note {i}: {x}" for i, n in enumerate(notes, 1) if (x := of(n)).strip())
                   for of in (lambda n: n["note"], lambda n: _decompose.without_the_plans(n.get("words", n["note"]))))
    # …a file the admission refuses is this round's to repair, never a dead end: the go's refusal sends the customer
    # here, and the round itself built the file first and died on the same refusal (V3_cc2, 2026-11-01)
    with _booked(ledger, llm):
        spec = _decompose.repaired_before_build(p["spec"], p["goal"], llm, p["executor"], back, e, ROOT_ID, pins, noted, cuts, goal, sent)
    _, rid, _ = build_graph_live(spec, p["goal"], e, root_id=ROOT_ID, assignee=agent_id())
    cuts.went(spec, extract_spec(e, str(rid)))
    before = p["spec"]                          # the plan as the customer has it — what the answer says changed
    # …the review's verdicts on the root criteria too: handed only the goal's undecided obligations, the round never
    # learnt which criterion its children leave unsecured, and answered each note with more root criteria the next
    # review marked insufficient, the children's criteria as they were (regex, haiku, 2026-11-13)
    gaps = {v["criterion"]: v for v in p["review"].get("criteria_verdicts") or ()
            if v.get("verdict") in ("insufficient", "uncertain")}
    split = [f"[{v['verdict']}] {c} — {v.get('why', '')}" for c, v in gaps.items()]
    open_ = [undecided_line(g) for g in p["review"].get("undecided_obligations") or () if not g.get("kept")]
    # …AND WHAT THE NOTES REQUIRE, read as obligations by the gate's own question: handed only the note's prose, a round
    # carried seven of the eight operations it named, and no review read the eighth (`sub`): the reviews read the goal
    # alone, the AUTO run delivered an engine without it (FM-1.f, regex, haiku, 2026-11-13). The note is one more utterance
    # over the goal, read once over the file's reading (`runner.read_his_words`); what every earlier one obliges is on it
    # and handed again, since a later round may drop what carried it.
    root = e.graph.get_task(TaskId(str(rid)))
    for n in notes:
        e.mint(rid, "note", n["note"], n["id"])
    runner.take_reading(e, root, p["review"])
    with _booked(ledger, llm):
        asked = runner.stated(e, root, runner.read_his_words(e, root.id, llm), "note")
    findings = "# THE CUSTOMER'S NOTE ON THIS PLAN\n" + note.strip() + (
        "\n\n# WHAT THE CUSTOMER'S NOTES REQUIRE (a criterion with a pinned check probing it carries each)\n"
        + "\n".join(f"- {g.get('obligation')} — breaks if: {g.get('admits')}" for g in asked) if asked else "") + (
        f"\n\n# ROOT CRITERIA THE PARTS DO NOT SECURE (the plan's review)\n{_decompose.SPLIT_DEFECT}{_decompose.OVER_STRICT}\n"
        + "\n".join(split) if split else "") + (
        "\n\n# LINES OF THE GOAL KEPT AGAINST A REPAIR: a change that takes one is undone; answer at the parts\n"
        + "\n".join(f"- {k['criterion']}: «{k['line']}» — {k['why']}" for k in kept) if (kept := goal.kept_lines(spec)) else "") + (
        "\n\n# OBLIGATIONS OF THE GOAL NO PINNED CHECK DECIDES (the plan's review)\nA pinned check closes each: on "
        "the criterion that already states the clause — the root's, or that of the part that builds it; a new root "
        "criterion only where none states it.\n" + "\n".join(open_) if open_ else "") + cuts.to_answer() + (
        "\n\n# REPORTED (the plan's review): what a dependency carries; nothing is owed for it\n" + "\n".join(lost)
        if (lost := reported(p["review"])) else "") + (
        "\n\n# READ AT CONTACT (the plan's review): nothing is owed for what it says of these — the customer judges "
        "them on the result\n" + "\n".join(f"- {x}" for x in told) if (told := at_contact(p["review"]).get("at_contact")) else "")
    with _booked(ledger, llm):
        changed, made, problems = _decompose.refine_with(e, p["goal"], rid, agent_id(), llm,
                                                      findings, progress=back, executor=p["executor"], pins=pins,
                                                      asks=noted, cuts=cuts, goal=goal)
    changed = changed or spec != p["spec"]        # …the repair before the build changed it too
    after = _exact_kept(before, extract_spec(e, str(rid)))
    with _booked(ledger, llm):
        _decompose.heard_again(e, rid, p["goal"], llm, cuts, after, back)
        _decompose.unasked_again(e, rid, p["goal"], llm, noted, goal)
    after, lost = _produced(e, p["goal"], after, cuts)
    runner.keep_clauses_read(e, TaskId(str(rid)), goal.clauses_read())
    pinned = pins.review(after)
    # …said as what it is: one round read the note TOGETHER with the review's open findings, so a change is the round's,
    # not proven the note's; and an unchanged plan is the system's answer to the note, the review below its reasons
    head = ("what the round that read this note (with the review's open findings) changed:" if changed else
            "the plan is unchanged: the round that read this note folded nothing into it — the plan as it stands, "
            "and the review below, are the answer; send a sharper note, or name a stronger model")
    answer = [head] + (changes(before, after) if changed else []) + [
        f"given up by the person's note, holding the go no more: «{x}»" for part, x in cuts.ended_by_him if not cuts.holds(part, x)]
    review = _review(e, rid, review_model, execution, ledger, pinned,
                     beyond_said(after, p["goal"] + "\n\n" + noted, before, p["review"].get(BEYOND) or (), cuts), cuts)
    review = _with_reported(_answered_at_the_goal(review, goal, after, review_model, execution, ledger), lost)
    if left := unrepaired(before, after, [c for c, v in gaps.items() if v["verdict"] == "insufficient"],
                          {f["criterion"] for f in goal.ended}):
        wider = [c["name"] for c in after.get("root_criteria") or () if c["name"] not in _crits(_parts(before)[ROOT_ID])]
        answer.append(f"NOT REPAIRED — the review found the parts do not secure {', '.join(left)}, and the round "
                      "changed no criterion of a part mapped to it" + (f" (it added root criteria {', '.join(wider)})"
                                                                       if wider else "")
                      + ": the split's defect is repaired at the parts, by criteria with pinned checks mapped to it — or at "
                        "that criterion, where it demands more than the person's words, once the result the finding names is "
                        "read to pass every check left of it")
    answer += _undone(goal, after, notes)
    if left := still_open(note, before, after, review) + [
            f"[uncarried] {g.get('obligation')} — {g.get('admits')}"[:300] for g in review.get("undecided_obligations") or ()
            if runner.act_of(g) == "note"]:
        answer.append("NOT ANSWERED — the review still finds open what this note is about: " + "; ".join(left)
                      + ". The note is not spent: refine again with it (a sharper wording, or a stronger `model`)")
    return artifact.render(p["goal"], after, _with_goal(cuts.into(back.into(review, after), after), goal, after),
                           _told(p["notes"], notes, note, model, answer + [f"open: {x}" for x in problems]), p["executor"])


def _produced(e: Engine, goal: str, spec: dict, cuts: "_decompose.Cuts") -> tuple[dict, list[str]]:
    """`with_producers` of the plan `spec` the rounds left in `e`, which is built again where that changed it: the review reads the
    plan the file holds."""
    now, lost = with_producers(spec, cuts)
    if now != spec:
        build_graph_live(now, goal, e, root_id=ROOT_ID, assignee=agent_id())
    return now, lost


def _with_reported(review: dict, lines: list[str]) -> dict:
    """`review` with `lines` among what it says, holding nothing."""
    return {**review, "semantic_findings": "\n".join(filter(None, [review.get("semantic_findings"), *lines]))} if lines else review


def _the_plans_own(p: dict) -> list[str]:
    """What the plan file `p` says beside its findings that its reader is told to send back, or may: what its go refuses, one by one
    and strung together, the checks bash refuses, and what its notes were answered, whole and line by line."""
    refused = _decompose.go_refusals(p["spec"], p["goal"], review=p["review"])
    answers = [str(n.get("answer") or "") for n in p["notes"]]
    return [*refused, " | ".join(refused), *((p["review"].get(PINS) or {}).get("cannot_run") or ()), *answers, *(x for a in answers for x in a.splitlines())]


def _undone(goal: GoalCuts, spec: dict, notes: list) -> list[str]:
    """What the note's answer says of the changes of the goal this round undid: each line kept, why, his words that state it, and
    what has it read anew."""
    kept = [k for k in goal.kept_lines(spec) if k["id"] in goal.undone]
    return ["UNDONE — a change took from the goal what stands again: " + "; ".join(
        f"{k['criterion']}: «{k['line']}» — {k['why']}" + (f": «{k['his_words']}»" if k.get("his_words") else "") for k in kept)
        + (". The note is the person's own, and it was read with his other words: a note that says what he gives up has the line "
           "read anew" if any("words" in k for k in kept) and notes and notes[-1]["his"] and notes[-1].get("words", "said") else
           "".join(f". {u[0].upper()}{u[1:]}" for u in dict.fromkeys(k["until"] for k in kept)))] if kept else []


def _told(had: list, notes: list, note: str, model: str, answer: list[str]) -> list[dict]:
    """A plan file's notes `had` with this one and its answer, each with words under its id and whose it is (`notes`)."""
    said = {n["id"]: n for n in notes}
    told = had + [{"note": note, "by": model, "answer": "\n".join(answer)}]
    return [{**n, **{k: said[i][k] for k in ("id", "his", "words") if k in said[i]}} if (i := f"note{k}") in said else n for k, n in enumerate(told, 1)]


def _found(verdicts: list[dict]) -> str:
    """What a review found of the goal's criteria, a line each."""
    return "\n".join(f"[{v['verdict']}] {v['criterion']} — {v.get('why', '')}" for v in verdicts)


def _answered_at_the_goal(review: dict, goal: GoalCuts, spec: dict, model: str, execution=None, ledger=None) -> dict:
    """`review` of the plan `spec` with each earlier finding on a criterion of the goal that a change of that goal was tried on:
    ended where the change stands and the finding's result is read to pass every check left of it (`GoalCuts.answered`), else open,
    whatever this review says of the criterion."""
    if not goal.findings:
        return review
    llm = llm_factory(model, execution=execution)

    def passes(result: str, checks: list) -> bool:
        """Is the result read to pass each of the checks?"""
        said = passes_each(llm, result, checks)
        return len(said) == len(checks) and set(said.values()) == {PASSES}

    def repaired(f: dict, since: dict) -> bool:
        """Was a part changed since that is mapped to the finding's criterion, or to one that says a line it is held on?"""
        at = [n for n, c in _crits(_parts(spec)[ROOT_ID]).items() if n == f["criterion"] or goal.on(c, f["held"])]
        return unrepaired(since, spec, at) != at
    with _booked(ledger, llm, Stage.L2_CHECK_PLAN):
        still = goal.answered(spec, repaired, passes)
    read = {v["criterion"]: v for v in review.get("criteria_verdicts") or ()}
    if kept := {f["criterion"]: {k: f[k] for k in ("criterion", "verdict", "why")} for f in still
                if read.get(f["criterion"], {}).get("verdict", "sufficient") == "sufficient"}:
        review = {**review, "criteria_verdicts": list((read | kept).values()), "semantic_covered": False,
                  "semantic_findings": "\n".join(filter(None, [review.get("semantic_findings"), _found(list(kept.values()))]))}
    return review


def _with_goal(review: dict, goal: GoalCuts, spec: dict) -> dict:
    """`review` with the record of the plan's goal (`GoalCuts.into`): a criterion listed there as cut is not said again among
    what the repair took back."""
    cut = {e["criterion"] for e in goal.entries(spec)}
    left = [x for x in review.get("taken_back") or () if not ((m := re.match(rf"{ROOT_ID} / (.+?) leaves: ", x)) and m[1] in cut)]
    return goal.into({k: v for k, v in review.items() if k != "taken_back"} | ({"taken_back": left} if left else {}), spec)


def notes_of(notes: list) -> list[dict]:
    """A plan file's notes with words, each {id, note, his}: its id its place (`note1`, …) where an earlier build wrote
    none, and his only where the file says the person's login sent it — and `words` where some of it is the plan's (`cuts.own_words`)."""
    return [{"id": n.get("id") or f"note{k}", "note": n["note"], "his": bool(n.get("his")), **({"words": n["words"]} if "words" in n else {})}
            for k, n in enumerate(notes or (), 1) if str(n.get("note", "")).strip()]


def still_open(note: str, before: dict, after: dict, review: dict) -> list[str]:
    """The root criteria the note names, or the round added, that the review run after it still finds the children do
    not secure. A round that answered a note asking to give the parts the checks a root criterion needs by adding one
    more root criterion — which the review then marked insufficient — had answered nothing, and the one note was spent
    (a tester's regex run, 2026-11-13)."""
    names = {c["name"] for c in after.get("root_criteria") or ()}
    asked = {n for n in names if n in note} | (names - {c["name"] for c in before.get("root_criteria") or ()})
    found = [x.strip() for x in str(review.get("semantic_findings") or "").splitlines()]
    return [x[:200] for x in found if x.startswith(("[insufficient]", "[uncertain]"))
            and x.split("]", 1)[1].strip().split(" ", 1)[0] in asked]


def unrepaired(before: dict, after: dict, gaps: list[str], ended=()) -> list[str]:
    """The root criteria of `gaps` — those the review found the parts do not secure — the round left as the review
    read them: still the root's, no part mapped to one mapped anew or its criteria changed, and its finding not `ended` by a
    cut of the criterion itself."""
    a, b, old = _parts(before), _parts(after), _pairs(before)
    touched = {c for c, k in _pairs(after) if (c, k) not in old or _crits(a.get(k, {})) != _crits(b.get(k, {}))}
    return [c for c in gaps if c in _crits(b[ROOT_ID]) and c not in touched and c not in ended]


def _pairs(s: dict) -> set:
    """{(root criterion, part id)} of a spec's mappings."""
    return {(m["criterion"], m["child_id"]) for m in s.get("mappings") or ()}


def beyond_said(spec: dict, request: str, before: dict | None = None, said=(), cuts: "_decompose.Cuts | None" = None) -> list[str]:
    """Each criterion of `spec` the system wrote that the request (with the customer's notes) does not ask, as the plan
    file says it: its own requirement, not the person's (`decompose.beyond_the_request`). Read are the criteria written
    now — every one, or with the plan of `before`, those that differ from it; one standing as it was is said again only
    where the plan's review `said` it of these words (`still_beyond`), so a plan the person's agent wrote is never reviewed. Never a gate. One that
    pins a sentence kept in its part (`cuts`) is no such criterion while the sentence is kept, and is one once it is cut."""
    was = {(n, c.get("name")): _decompose.criterion_key(c) for n, x in _parts(before or {}).items()
           for c in x.get("criteria") or ()}
    kept = _decompose.still_beyond(said, spec, request)
    return [line for n, c in _decompose.beyond_the_request(spec, request, True) if not (cuts and cuts.pins_one(n, c, spec))
            and ((line := _decompose.beyond_line(n, c)) in kept or was.get((n, c.get("name"))) != _decompose.criterion_key(c)
                 or cuts and cuts.pinned_what_left(n, c, spec))]


def _exact_kept(before: dict, after: dict) -> dict:
    """`after`, each check the round left as it was (one command, one expectation) still `exact` where it was: a model
    re-emitting a criterion left the flag out, and a note about two checks silently loosened six others (tracker,
    Sonnet, 2026-11-03). What the system runs exactly is no less so for a round that did not mean to change it — nor
    under a shorter bound: a stated `bound_s` the round left out is kept as well."""
    was = [p for x in _parts(before).values() for c in x.get("criteria") or () for p in c.get("check") or ()]
    exact = {(p.get("command"), p.get("expect")) for p in was if p.get("exact") is True}
    bound = {(p.get("command"), p.get("expect")): p["bound_s"] for p in was if p.get("bound_s") is not None}
    for x in _parts(after).values():
        for c in x.get("criteria") or ():
            for p in c.get("check") or ():
                if (k := (p.get("command"), p.get("expect"))) in exact:
                    p["exact"] = True
                if k in bound and p.get("bound_s") is None:
                    p["bound_s"] = bound[k]
    return after


def _parts(s: dict) -> dict:
    """{part id: part} of a spec, the root's own criteria under the root's id."""
    return {ROOT_ID: {"criteria": s.get("root_criteria") or []}, **{x["id"]: x for x in s.get("subtasks") or ()}}


def _crits(x: dict) -> dict:
    """{criterion name: criterion} of a part."""
    return {c["name"]: c for c in x.get("criteria") or ()}


def changes(old: dict, new: dict) -> list[str]:
    """What a refine changed in the plan, part by part and criterion by criterion — read off the two specs."""
    a, b, out = _parts(old), _parts(new), []
    out += [f"part added: {k} — {b[k].get('name', '')}" for k in b if k not in a]
    out += [f"part removed: {k}" for k in a if k not in b]
    for k in (k for k in b if k in a):
        ca, cb = _crits(a[k]), _crits(b[k])
        out += [f"{k}: criterion added: {n}" for n in cb if n not in ca]
        out += [f"{k}: criterion removed: {n}" for n in ca if n not in cb]
        out += [f"{k}: criterion changed: {n}" for n in cb if n in ca and cb[n] != ca[n]]
        if k != ROOT_ID and {f: a[k].get(f) for f in ("name", "description", "writes", "runs")} != \
                {f: b[k].get(f) for f in ("name", "description", "writes", "runs")}:
            out.append(f"{k}: contract text changed")
        if k != ROOT_ID and a[k].get("split_after") != b[k].get("split_after"):
            out.append(f"{k}: split deferred until {', '.join(b[k]['split_after'].get('after') or ())} deliver"
                       if b[k].get("split_after") else f"{k}: no longer deferred — split now")
    deps = lambda s: {(d["from"], d["to"]) for d in s.get("deps") or ()}                  # noqa: E731
    out += [f"mapping added: {c} ← {k}" for c, k in sorted(_pairs(new) - _pairs(old))]
    out += [f"mapping removed: {c} ← {k}" for c, k in sorted(_pairs(old) - _pairs(new))]
    out += [f"dependency added: {f} → {t}" for f, t in sorted(deps(new) - deps(old))]
    out += [f"dependency removed: {f} → {t}" for f, t in sorted(deps(old) - deps(new))]
    if old.get("accepted_risks") != new.get("accepted_risks") or old.get("denial") != new.get("denial"):
        out.append("the register changed")
    return out or ["the round folded, but no part, criterion, mapping, dependency or risk differs"]


def text_of(plan: str) -> str:
    """A plan file's text, from its path or as given."""
    return Path(plan).read_text(encoding="utf-8") if "\n" not in plan and Path(plan).is_file() else plan


def kept(text: str) -> Path:
    """The plan file kept in the state directory under its content's hash — the system's own file, no node's place — its
    bytes that text's on every platform: a text mode wrote CRLF on Windows, so what an answer held was not the file."""
    path = data_dir() / "plans" / f"{hashlib.sha256(data := text.encode()).hexdigest()[:12]}.gfso"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def mark_reviewed(text: str) -> None:
    """Record that the system's own review was run over exactly `text` — keyed to its content, beside the kept file."""
    (at := _reviewed_at(text)).parent.mkdir(parents=True, exist_ok=True)
    at.write_text("", encoding="utf-8")


def was_reviewed(text: str) -> bool:
    """Did the system's own review run over exactly this text (`mark_reviewed`)? A `[review]` line in a file is no
    such record: the agent's own file could carry one (critic over f5b1f88)."""
    return _reviewed_at(text).is_file()


def _reviewed_at(text: str) -> Path:
    return data_dir() / "plans" / f"{hashlib.sha256(text.encode()).hexdigest()}.reviewed"


def scratch() -> Engine:
    """An engine of its own in memory, the plan drafted, built and read there and nothing kept (`runner.draft_engine`)."""
    return runner.draft_engine()


@contextlib.contextmanager
def _booked(ledger, llm, stage=Stage.DECOMPOSER):
    """What `llm` spends here, on `ledger`, the book of the project that asked (`Engine.record_llm_usage`), though the
    call fail: no node holds a plan, and a person read $0.00 spent over ten minutes of planning (rehearsal, 2026-11-03)."""
    try:
        yield
    finally:
        if ledger is not None:
            ledger(stage, llm, TaskId(ROOT_ID))


class _TakenBack:
    """The authoring's progress, passed on, with what its repair took back kept — a criterion back to its admitted text,
    or one that never had any and left — for the plan file the customer reads before the go. Stranger run s17b: the core
    criterion left, said only on a progress line, and the go was given without hearing it."""

    def __init__(self, progress):
        self.progress, self.said = progress, []

    def __call__(self, msg: str) -> None:
        if "is taken back:" in msg:
            self.said += msg.split("is taken back:", 1)[1].strip().split(" | ")
        if self.progress is not None:
            self.progress(msg)

    def into(self, review: dict, spec: Optional[dict] = None) -> dict:
        """`review` with what was taken back, where there was any — of what left, only what is not in the final plan
        `spec`: the lines accumulate over the rounds, and one a later round wrote again, admitted, is not gone."""
        said = [x for x in dict.fromkeys(self.said) if spec is None or not _back_in(x, spec)]
        return {**review, "taken_back": said} if said else review


def _back_in(line: str, spec: dict) -> bool:
    """Is what this taken-back line says left — a node's criterion (`<node> / <name> leaves: …`) or a part (`<part>
    leaves: the part …`) — in the plan `spec`?"""
    parts = {str(k.get("id")): k for k in spec.get("subtasks") or ()}
    if m := re.match(r"(.+?) / (.+?) leaves: ", line):
        node = spec.get("root_criteria") if m[1] == ROOT_ID else (parts.get(m[1]) or {}).get("criteria")
        return m[2] in {c.get("name") for c in node or ()}
    return bool((m := re.match(r"(\S+) leaves: the part", line)) and m[1] in parts)


def _review(e: Engine, rid, model: str, execution=None, ledger=None, pins: dict | None = None,
            beyond: list | None = None, cuts: "_decompose.Cuts | None" = None) -> dict:
    """The Level-2 review of the plan, its open obligations those of the goal and of the customer's notes on it (`refine`)
    that no pinned check decides, each naming the sentence that states it, and the reading they are of (`_READING_KEYS`);
    with what bash read of its pins (`pins_on_the_base`, `PinsOnTheBase.review`) — written where the customer reads the
    plan, never a gate. Each sentence kept in a part against a repair (`cuts`) is one of its open findings until a check of
    the plan is found to refuse its result."""
    llm = llm_factory(model, execution=execution)
    with _booked(ledger, llm, Stage.L2_CHECK_PLAN):
        c = json.loads(json.dumps(asdict(runner.review_decomposition(e, TaskId(str(rid)), llm=llm)), default=str))
        still, closed = runner.still_kept(e, TaskId(str(rid)), llm, cuts.settled(extract_spec(e, str(rid))).held(str(rid))) if cuts else ([], [])
    if still or closed:
        c["undecided_obligations"] = cuts.with_kept(str(rid), still, closed, c["undecided_obligations"] or [])
        c["semantic_covered"] = c["semantic_covered"] and not still
        c["semantic_findings"] = "\n".join(x for x in (c["semantic_findings"], *map(undecided_line, cuts.held(str(rid)))) if x)
    rec = e.get_critique(TaskId(str(rid))) or {}
    # …the residue off the record: a split's round reads no goal, and what that reading left to contact stands there
    return _no_nulls({"by": model, **{k: c[k] for k in _REVIEW_KEYS}, "residue": rec.get("residue", c["residue"]),
                      **({"unread": c["unread"]} if c["unread"] else {}),
                      **{k: rec.get(k) for k in _READING_KEYS},
                      **({PINS: pins} if pins else {}), **({BEYOND: beyond} if beyond else {})})


def _no_nulls(x):
    """`x` as the file keeps it: TOML has no null, so a field that is one is left out."""
    if isinstance(x, dict):
        return {k: _no_nulls(v) for k, v in x.items() if v is not None}
    return [_no_nulls(v) for v in x] if isinstance(x, list) else x
