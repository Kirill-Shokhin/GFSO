"""The frontier an agent reads costs no more than the handoff it replaces, and puts nothing out of reach.

`next_steps` answered an agent with its JSON: 66 KB for the development graph's opening read against a 12 KB handoff
(2026-12-02). At the agent's door it is now a text digest rendered from the steps' fields: each step on its line with
its action, id, name and criteria; a directive part the engine said by one of its templates is stated once and marked
on the step, only where every variable the template takes stands in the line; any other text verbatim; a refuted PASS
verbatim; offers counted per direction, waits on producers counted per party whose move their retraction is — that
move named — and a flag said once over the ids it stands on, each with the call that lists them; any other wait (on
children, a plan, a running check) whole; a structure it does not know named with its size and the door that answers
it whole. Its size follows the steps, not the waits or the flags. A party who holds none of it reads it as small. The
JSON the page and every program read is untouched.

The fixture has the development graph's form: ids five levels deep, a consumer on several producers and a producer
under several consumers, one producer outside the opening's root, a refuted PASS, deadline flags.

Mutation controls: a step dropped, a refuted PASS dropped, an offer count changed, a wait count changed, a flagged id
dropped — each turns the completeness check red."""
from __future__ import annotations

import asyncio
import copy
import json
import re
from collections import Counter
from contextvars import ContextVar
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from gfso import tools as T, tools_llm as TL
from gfso.api.server import create_app
from gfso.config import caller_id
from gfso.engine import frontier as F
import gfso.mcp.digest as D
from gfso.mcp.digest import LISTED, MARKS, frontier_digest
from gfso.mcp.server import _bind
from gfso.core.types import DoneReason, State, TaskId
from tests.support import REGISTER, criterion, declare, make_engine, reviewer_passes, splits_before_the_draft_gate

DIRS, AREAS, LEAVES, PRODUCERS = 4, 3, 20, 3
HANDOFF = 12_000
ME = caller_id()     # …the agent at the door holds the work it reads
BASE = "root.engineering"
OUTSIDE = "root.author.a_call_the_person_makes"
_BASE = ContextVar("base", default=BASE)        # …the root a check reads its digest's relative ids under


def _in(days: float) -> str:
    return (datetime.now() + timedelta(days=days)).isoformat()


def _node(tid, name, crit, covers, deadline, who=ME):
    return {"task_id": tid, "spec": {"name": name, "description": name, "criteria": [criterion(crit, name)]},
            "assignee": who, "covers": [covers], "deadline": deadline}


def _split(e, parent, kids, crit):
    """`parent` taken and split into `kids` ({id: (name, deadline)}), each covering its criterion `crit`."""
    T.signal(e, parent, "ACCEPT", ME)
    T.decompose(e, parent, [_node(k, nm, f"k_{k.replace('.', '_')}", crit, dl) for k, (nm, dl) in kids.items()],
                accepted_risks=REGISTER)
    e.wait_idle()


def _dev_shaped(consumers: int = 5):
    """root → engineering → DIRS directions → AREAS areas → LEAVES leaves. In each area the first PRODUCERS leaves
    produce and the next `consumers` leaves each consume two of them (deadlines before theirs: CHECK-3 flags on the
    area); an area past the first also consumes its direction's first area, and one leaf a node outside engineering.
    The first area's leaves are the reader's, the others another party's; one leaf is in work, one delivered, one
    passed and refuted."""
    e = make_engine()
    e.start()
    T.create_task(e, "root", {"name": "the product", "description": "goal",
                              "criteria": [criterion("eng", "engineering"), criterion("auth", "the author")],
                              "accepted_risks": REGISTER}, assignee=ME, deadline=_in(90))
    e.wait_idle()
    T.signal(e, "root", "ACCEPT", ME)
    T.decompose(e, "root", [_node(BASE, "Engineering", "e", "eng", _in(80)),
                            _node("root.author", "The author's hands", "a", "auth", _in(80))], accepted_risks=REGISTER)
    e.wait_idle()
    _split(e, "root.author", {OUTSIDE: ("A call the person makes", _in(60))}, "a")
    dirs = [f"{BASE}.dir_{i}_the_framework_meets_its_canon" for i in range(DIRS)]
    _split(e, BASE, {d: (f"Direction {i}: the framework meets its canon", _in(70)) for i, d in enumerate(dirs)}, "e")
    for i, d in enumerate(dirs):
        areas = [f"{d}.area_{j}_basic_use_works" for j in range(AREAS)]
        _split(e, d, {a: (f"Area {i}.{j}: basic use works", _in(60)) for j, a in enumerate(areas)},
               f"k_{d.replace('.', '_')}")
        for j, a in enumerate(areas):
            leaves = [f"{a}.leaf_{k}_a_check_is_decided_by_its_exit" for k in range(LEAVES)]
            T.signal(e, a, "ACCEPT", ME)
            T.decompose(e, a, [_node(lf, f"Leaf {i}.{j}.{k}: a check is decided by its exit",
                                     f"k_{lf.replace('.', '_')}", f"k_{a.replace('.', '_')}",
                                     _in(50 if k < PRODUCERS else 40), ME if j == 0 else "w")
                               for k, lf in enumerate(leaves)],
                        accepted_risks=REGISTER)
            e.wait_idle()
            for k in range(PRODUCERS, PRODUCERS + consumers):
                for p in (k % PRODUCERS, (k + 1) % PRODUCERS):
                    declare(e, leaves[p], leaves[k], glue="reads it")
                if j:
                    declare(e, f"{areas[0]}.leaf_0_a_check_is_decided_by_its_exit", leaves[k], glue="reads it")
            if i == j == 0:
                declare(e, OUTSIDE, leaves[PRODUCERS], glue="reads it")
    e.wait_idle()
    for n, tid in enumerate(f"{d}.area_0_basic_use_works.leaf_{LEAVES - 1}_a_check_is_decided_by_its_exit"
                            for d in dirs[:3]):
        T.signal(e, tid, "ACCEPT", ME)
        if n:
            T.signal(e, tid, "DELIVER", ME, result="built it")
        if n == 2:
            reviewer_passes(e, tid, reviewer="validator")
            T.signal(e, tid, "PASS", ME)
            c = e.graph.get_task(tid).spec.criteria[0].name
            e.record_exec_verdict(tid, "FAIL", [c], "instrument", per_criterion=[
                {"criterion": c, "verdict": "fail", "evidence": f"ran `check {c}`: it failed", "behaviours": [f"{c} holds"]}])
        e.wait_idle()
    # …and a whole delivered over children of its own that have not passed: it waits on them
    t = e.graph.get_task(TaskId(f"{dirs[-1]}.area_{AREAS - 1}_basic_use_works"))
    t.state = State.VALIDATING
    e.graph.save_task(t)
    e.wait_idle()
    return e


def _read(e):
    """The opening's read: the JSON the page reads, and what the agent's door answers for the same root."""
    out = TL.next_steps(e, root_id=BASE)
    return out, json.dumps(out, ensure_ascii=False, default=str), asyncio.run(
        _bind(e, TL.TOOLS["next_steps"])(root_id=BASE))


@pytest.fixture(scope="module")
def graph():
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("GFSO_L2_GATE", "0")
        e = _dev_shaped()
        yield (e, *_read(e))
        e.stop()


def _rel(i: str, base: str = BASE) -> str:
    base = _BASE.get() if base is BASE else base
    return "." if i == base else i[len(base) + 1:] if i.startswith(base + ".") else i


def _unreached(out: dict, text: str, reader: str = ME, base: str = BASE) -> list[str]:
    """What of the JSON frontier the digest does not put within reach — read off the answer's fields, independently of
    the renderer: every step, offer and wait, and every call the JSON names a move by."""
    token = _BASE.set(base)
    try:
        return _missing(out, text, reader) + [f"the call {c}" for c in sorted(_calls(out) - _calls(text))]
    finally:
        _BASE.reset(token)


def _calls(said) -> set:
    """The calls a text (or every string of an answer) names a move by: `verb(`."""
    return set(re.findall(r"\b([a-z]+_[a-z_]+)\(", said if isinstance(said, str) else json.dumps(said, default=str)))


def _readers(s: dict, out: dict, reader: str) -> bool:
    """Read off the step's fields, apart from the renderer: the reader's own step, one the mode makes on his node, one
    on a node he holds, or one on a producer a node of his waits for."""
    parts = [n for n, _ in getattr(s.get("directive"), "parts", None) or ()]
    ours = {p for w in out.get("waiting") or () if str(w.get("assignee")) == reader for p in w.get("waits_on") or ()}
    return (bool(s.get("mine")) or bool({"HELD_BY_MODE", "MADE_FOR_HIM"} & set(parts))
            or str(s.get("assignee")) == reader or s["task_id"] in ours)


def _missing(out: dict, text: str, reader: str) -> list[str]:
    lines, miss = text.splitlines(), []
    # …another party's step, offer or not, is counted by its holder on one line, each holder's read listing them
    theirs = Counter(str(s.get("performed_by")) for s in out.get("steps") or () if not _readers(s, out, reader))
    line = next((ln for ln in lines if ln.startswith("# others' steps (")), "")
    counted = dict(re.findall(r"(\S+) (\d+)", line.split(": ", 1)[1].split(" — ")[0])) if line else {}
    miss += [f"{h}'s steps: {counted.get(h)} of {n}" for h, n in theirs.items() if counted.get(h) != str(n)]
    if theirs and "next_steps(actor=<holder>)" not in line:
        miss.append("the read that lists a holder's steps")
    offers = [s for s in out.get("steps") or () if T.is_offer(s) and _readers(s, out, reader)]
    by_dir = {}
    for s in offers:
        by_dir.setdefault(_rel(s["task_id"]).split(".")[0], []).append(s)
    for d, ss in by_dir.items():
        counted = sum(int(m.group(1)) for ln in lines if (m := re.fullmatch(rf"{re.escape(d)} \((\d+)\)", ln)))
        named = sum(f"{_rel(s['task_id'])}  {s['name']}" in lines for s in ss)
        if counted + named != len(ss):
            miss.append(f"offers under {d}: {counted + named} of {len(ss)}")
    for s in out.get("steps") or ():
        if T.is_offer(s) or not _readers(s, out, reader):
            continue
        hit = [ln for ln in lines if re.match(rf"{s['action']}(\[\w+\])?( ∥)? {re.escape(_rel(s['task_id']))}  "
                                              rf"{re.escape(s['name'])}(\s|$)", ln)]
        if not hit or not all(c in hit[0] for c in s["criteria"]):
            miss.append(f"step {s['task_id']}")
            continue
        for name, v in getattr(s["directive"], "parts", None) or ((None, s["directive"]),):
            if name is None:
                ok = v.strip().removeprefix("| ") in hit[0]
            elif name == "DEADLINE_FLAG":
                kinds = ", ".join(k + (f"×{n}" if n > 1 else "") for k, n in Counter(v["_kinds"]).items())
                ok = any(ln.startswith("# flags (") and ln.endswith(F.SAYS["DEADLINE_FLAG"]) for ln in lines) and any(
                    ln.startswith(kinds + ": ") and _rel(s["task_id"]) in _expanded(ln[len(kinds) + 2:]) for ln in lines)
            elif MARKS.get(name, "?") in (re.match(r"\w+\[(\w+)\]", hit[0]) or ["", ""])[1]:
                ok = any(ln.startswith(f"[{MARKS[name]}] says: {F.SAYS[name]}") for ln in lines) and (
                    name != "CARRY_ON" or all(_rel(p, s["task_id"]) in hit[0] for p in v["_parts"]))
            else:
                ok = F.SAYS[name].format(**v).strip().removeprefix("| ") in hit[0]
            if not ok:
                miss.append(f"{name or 'text'} of {s['task_id']}")
    for w in out.get("waiting") or ():
        if w not in _deps(out) and not any(ln.startswith(f"{_rel(w['task_id'])} [{w['kind']}] ← ") and w["why"] in ln
                                           and w["opens_with"] in ln and all(
                                               _rel(p, w["task_id"] if p.startswith(w["task_id"] + ".") else BASE) in ln
                                               for p in w["waits_on"]) for ln in lines) and not _grouped(w, out, lines):
            miss.append(f"{w['kind']} wait of {w['task_id']}")
    if _deps(out):
        drop = F.SAYS["DEP_WAIT_DROP"].format(p="<producer>", t="<consumer>")
        if not any(ln.startswith(f"{len(_deps(out))} on producers not passed, because {F.DEP_WAIT_WHY}")
                   and drop in ln and "next_steps(root_id=<its id>)" in ln for ln in lines):
            miss.append("what a wait on producers is, and the move that opens it")
        said = {m.group(5): tuple(map(int, m.group(1, 2, 3, 4))) + (bool(m.group(6)),) for ln in lines
                if (m := re.fullmatch(r"(\d+) wait on (\d+) over (\d+), (\d+) their own — (.+?)'s( \(yours\))?", ln))}
        if said != _per_issuer(_deps(out), reader):
            miss.append("waits")
    if out.get("refuted_passes") and out["refuted_passes_note"] not in lines:
        miss.append("refuted note")
    return miss


def _grouped(w: dict, out: dict, lines: list) -> bool:
    """A wait said with others alike — by id under their line, which names what opens them — or its kind counted whole
    (each direction's read reaching it is `_a_kinds_reach`'s)."""
    kind = [x for x in out["waiting"] if x["kind"] == w["kind"]]
    return f"{len(kind)} [{w['kind']}]" in lines or any(
        re.match(rf"\d+ \[{w['kind']}\] ← ", ln) and str(w["opens_with"]) in ln and nxt.startswith("  ")
        and _rel(w["task_id"]) in _expanded(nxt.strip()) for ln, nxt in zip(lines, lines[1:]))


def _expanded(said: str) -> list[str]:
    """`p.{a, q.{b, c}}, r` read back into whole ids."""
    out, depth, start = [], 0, 0
    for i, ch in enumerate(said + ","):
        depth += (ch == "{") - (ch == "}")
        if ch == "," and depth == 0:
            item = said[start:i].strip()
            start = i + 1
            if m := re.fullmatch(r"([^{}]+?)\.\{(.*)\}", item):
                out += [f"{m.group(1)}.{x}" for x in _expanded(m.group(2))]
            else:
                out.append(item)
    return out


def _full(i: str, base: str) -> str:
    return base if i == "." else i if i == "root" or i.startswith("root.") else f"{base}.{i}"


def _waiting_ids(text: str, base: str) -> tuple[dict, dict]:
    """What a digest's waits on producers name: {id: marked ↑} listed by id, {direction: n} counted."""
    lines, listed, counted = text.splitlines(), {}, {}
    for k, ln in enumerate(lines):
        if not re.fullmatch(r"\d+ wait on .+", ln):
            continue
        for body in (ln.strip() for ln in lines[k + 1:k + 3] if ln.startswith("  ")):
            _read_list(body, base, listed, counted)
    return listed, counted


def _read_list(body: str, base: str, listed: dict, counted: dict) -> None:
    """One list line under a party's waits, read into `listed` and `counted`."""
    if m := re.fullmatch(r"by direction, each listed by next_steps\(root_id=<its id>\): (.+)", body):
        for item in m.group(1).split(", "):
            if mm := re.fullmatch(r"(.+) \((\d+)\)", item):
                counted[_full(mm.group(1), base)] = int(mm.group(2))
            else:
                listed[_full(item.rstrip("↑"), base)] = item.endswith("↑")
    else:
        listed.update({_full(x.rstrip("↑"), base): x.endswith("↑") for x in _expanded(body)})


def _unreached_waits(e, out: dict, text: str, base: str, reader: str = ME) -> list[str]:
    """Every node the JSON says waits on producers, reachable: in the digest by id (↑ exactly where a producer of its
    wait is not its own edge's), or counted under a direction whose read — made here — lists it so."""
    listed, counted = _waiting_ids(text, base)
    inherited = {w["task_id"]: any(p not in w["opens_with"].parts[0][1]["_free"] for p in w["waits_on"])
                 for w in _deps(out)}
    miss = [f"{i} marked {m}" for i, m in listed.items() if i in inherited and inherited[i] != m]
    miss += [f"{i} listed, not waiting" for i in listed if i not in inherited]
    under = lambda i, d: i == d or i.startswith(d + ".")
    miss += [f"{d} counted {n} of {sum(under(i, d) for i in inherited)}" for d, n in counted.items()
             if n != sum(under(i, d) for i in inherited)]
    reads = {}
    for i in set(inherited) - set(listed):
        d = next((d for d in counted if under(i, d)), None)
        if d is not None and d not in reads:
            sub = TL.next_steps(e, root_id=d, actor=reader)
            reads[d] = _waiting_ids(frontier_digest(sub, d, reader), d)[0]
        if d is None or i not in reads[d]:
            miss.append(f"{i} out of reach")
    return miss


def _deps(out) -> list:
    """The waits on a producer not yet passed: the ones the digest counts."""
    return [w for w in out.get("waiting") or () if w["kind"] == "dependency" and w["why"] == F.DEP_WAIT_WHY
            and getattr(w["opens_with"], "parts", [[None]])[0][0] == "DEP_WAIT_OPENS"
            and w["opens_with"].parts[0][1]["_plain"]]


def _per_issuer(waits, reader) -> dict:
    """Per party whose move a wait's retraction is: its waits, their producers, edges, edges of their own, and whether
    the party is the reader."""
    by = {}
    for w in waits:
        v = w["opens_with"].parts[0][1]
        n, ps, e, own, _ = by.get(v["_issuer"], (0, set(), 0, 0, None))
        by[v["_issuer"]] = (n + 1, ps | set(w["waits_on"]), e + len(w["waits_on"]),
                            own + sum(p in v["_free"] for p in w["waits_on"]), v["_issuer"] == reader)
    return {k: (n, len(ps), e, own, me) for k, (n, ps, e, own, me) in by.items()}


def _per_producer(waits) -> dict:
    """How many waits wait on each producer."""
    n = {}
    for w in waits:
        for p in w["waits_on"]:
            n[p] = n.get(p, 0) + 1
    return n


def _waiting(text: str) -> str:
    return text[text.index("\n# waiting"):]


def _section(text: str, name: str) -> str:
    """The digest's section `name`, from its heading to the next one."""
    i = text.index(f"\n# {name}")
    j = text.find("\n# ", i + 1)
    return text[i:j if j >= 0 else len(text)]


def test_the_read_costs_no_more_than_the_handoff_size(graph):
    e, out, page, text = graph
    offers = [s for s in out["steps"] if T.is_offer(s)]
    waits = out["waiting"]
    assert len(offers) >= 150 and len(waits) >= 50 and out["refuted_passes"], (len(offers), len(waits))
    assert any(s["flags"] for s in out["steps"]), "no deadline flag on the fixture's frontier"
    assert any(len(w["waits_on"]) > 1 for w in waits) and max(_per_producer(waits).values()) > 1
    assert any(not p.startswith(BASE) for w in waits for p in w["waits_on"]), "no producer outside the root read"
    assert max(len(s["task_id"].split(".")) for s in out["steps"]) >= 5
    assert isinstance(text, str)
    # …the statements of the nodes the reader holds taken are his own work's, each bounded by its own check
    # (test_an_opening_reads_its_taken_nodes_statements): the rest is what the handoff bounds
    taken = _section(text, "taken")
    assert out["taken"] and len(taken) <= D.STATEMENT * len(out["taken"]), (len(out["taken"]), len(taken))
    rest = text.replace(taken, "")
    assert len(rest.encode()) <= HANDOFF, len(rest.encode())
    assert len(page.encode()) >= 5 * len(rest.encode()), (len(page.encode()), len(rest.encode()))
    assert {w["kind"] for w in waits} >= {"dependency", "children"}


def _a_strangers_read(e) -> tuple[dict, str]:
    """The same frontier read by a party who holds none of it: every step said over as another's."""
    out = TL.next_steps(e, root_id=BASE, actor="a_stranger")
    return out, frontier_digest(out, BASE, "a_stranger")


def test_a_strangers_read_costs_no_more_than_the_handoff_size(graph):
    out, text = _a_strangers_read(graph[0])
    assert all(not s["mine"] for s in out["steps"]) and "# others' steps (" in text, text
    assert len(text.encode()) <= HANDOFF, len(text.encode())
    assert _unreached(out, text, "a_stranger") == []
    assert " (yours)" not in text and re.search(rf"^\d+ wait on .* — {ME}'s$", text, re.M), _waiting(text)


def test_the_issuer_of_a_waiting_consumer_is_told_its_retraction_is_his(graph):
    """The consumers' issuer reads the move his waits leave him — `remove_dependency` and revise, counted as his on his
    waits' line; told "none a move of yours", he was told a falsehood (validator over 0da3da4d)."""
    e, out, page, text = graph
    assert "none a move of yours" not in text
    assert F.SAYS["DEP_WAIT_DROP"].format(p="<producer>", t="<consumer>") in text, "the move itself named"
    assert re.search(rf"^\d+ wait on \d+ over \d+, [1-9]\d* their own — {ME}'s \(yours\)$", text, re.M), _waiting(text)
    assert _unreached(out, text) == []
    blind = frontier_digest(out, BASE, None)        # …mutation control: the reader not asked, his moves unsaid
    assert _unreached(out, blind), "the issuer's move dropped and the check stayed green"


def test_a_strangers_read_said_as_plain_words_is_past_the_handoff(graph, monkeypatch):
    """Mutation control: a template glued on as a plain `str` loses what the rest was said by — the reader's own read
    (a stranger's is counted by holder now, whatever its words) is then past the handoff."""
    monkeypatch.setattr(F, "said", lambda name, /, **v: F.plain(F.SAYS[name].format(**v)))
    out = TL.next_steps(graph[0], root_id=BASE)
    text = frontier_digest(out, BASE, ME).replace(_section(frontier_digest(out, BASE, ME), "taken"), "")
    assert len(text.encode()) > HANDOFF, len(text.encode())


def test_the_waits_grow_with_the_parties_not_with_the_waits_size():
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("GFSO_L2_GATE", "0")
        sections = {}
        for c in (4, 8):
            e = _dev_shaped(c)
            out, _, text = _read(e)
            sections[c] = (len(_deps(out)), _waiting(text))
            e.stop()
    (n4, w4), (n8, w8) = sections[4], sections[8]
    assert n8 >= 2 * n4 - 1, (n4, n8)
    assert len(w8.encode()) - len(w4.encode()) <= 8, (w4, w8)


KINDS = ["CHECK-3:deadlines", "§4.5(6):vertical_deadlines"]


def _synthetic(n: int, flagged: bool) -> dict:
    """`n` steps, each flagged or not, and `n` waits each on two producers of its own — one issuer over them all."""
    steps, waits = [], []
    for i in range(n):
        tid, flags = f"r.area.s{i}", [f"{k}: due after its parent" for k in KINDS] if flagged else []
        d = F.said("TAKE_LEAF", id=tid, name=f"S{i}", criteria=["c"])
        steps.append({"task_id": tid, "name": f"S{i}", "action": "accept", "criteria": ["c"], "mine": True,
                      "performed_by": ME, "flags": flags, "unmet_checks": [], "parallel_ok": False,
                      "directive": d + F.said("DEADLINE_FLAG", flags=flags, _kinds=KINDS) if flagged else d})
        on, t = [f"r.producers.p{i}_{j}" for j in range(2)], f"r.consumers.c{i}"
        waits.append({"task_id": t, "kind": "dependency", "why": F.DEP_WAIT_WHY, "waits_on": on,
                      "opens_with": F.said("DEP_WAIT_OPENS", producers=", ".join(on), _issuer=ME, _free=on, _plain=True)
                      + ", or ".join(F.SAYS["DEP_WAIT_DROP"].format(p=p, t=t) for p in on)})
    return {"complete": False, "steps": steps, "waiting": waits}


def test_the_size_follows_the_steps_not_the_waits_or_the_flags_size():
    """Waits added on producers of their own leave the digest's size where it was; a flag on every step costs each
    step its id, said once beside the flag, never the flag's words again (red on 8650d518: a line per producer, the
    flags on every step)."""
    digest = lambda n, flagged: frontier_digest(_synthetic(n, flagged), "r", ME)
    for n in (10, 40):
        assert _unreached(_synthetic(n, True), digest(n, True), base="r") == []
    waits = lambda n: len(_waiting(digest(n, False)).encode())
    assert waits(1200) - waits(300) <= 8, (waits(300), waits(1200))     # …past the listing's bound: counted
    size = lambda n, flagged: len(digest(n, flagged).encode())
    per_flag = (size(40, True) - size(40, False) - size(10, True) + size(10, False)) / 30
    assert per_flag <= len("s39, "), per_flag


def test_a_structure_it_does_not_know_is_named_not_dumped():
    """An answer key the digest does not render is never dropped; a large one is named with its size and the door that
    answers it whole — an `offers` map an older server sends is 20 KB."""
    offers = {f"root.engineering.d.o{i}": f"Offer {i}: a check is decided by its exit" for i in range(400)}
    text = frontier_digest({"complete": False, "steps": [], "waiting": [], "offers": offers, "run": {"state": "x"}},
                           BASE, ME)
    assert len(text.encode()) < 2_000, len(text.encode())
    assert re.search(r"^offers: <dict, 400 entries, \d+ B>$", text, re.M), text
    assert text.count("POST /api/run/next_steps answers it whole") == 1, text
    assert "run: state x" in text.splitlines()


def test_every_waiting_node_is_reachable_by_id(graph):
    """Each node waiting on producers is in the digest by id, or counted under a direction whose own read lists it by
    id — never only a number (critic over a8fe899b: 15 of 67 live waits were on no edge get_dependencies names). The
    fixture's waits are past the bound: counted, and every direction's read lists its own."""
    e, out, page, text = graph
    listed, counted = _waiting_ids(text, BASE)
    assert counted and len(_deps(out)) > 40, (counted, len(_deps(out)))
    assert _unreached_waits(e, out, text, BASE) == []
    assert any(listed.values()) or any("↑" in frontier_digest(TL.next_steps(e, root_id=d), d, ME) for d in counted), \
        "no wait through its whole's edge in the fixture"
    for d in counted:                       # …and a direction's read lists its own by id, in one hop
        again = _waiting_ids(frontier_digest(TL.next_steps(e, root_id=d), d, ME), d)[1]
        assert not [c for c in again if c.startswith(d + ".")], (d, again)


def _waits_at(e, root=None) -> set:
    return {(w["task_id"], w.get("kind"), tuple(map(str, w.get("waits_on") or ()))) for w in
            TL.next_steps(e, root_id=root).get("waiting") or ()}


def test_a_reads_waits_are_its_roots(graph):
    """A read at a root says the waits within it — every one the whole graph's read says there, and none outside: a wait
    elsewhere is no part of that read, and its walk costs the subtree. Control: the whole read holds waits outside each
    direction, so a read that kept them would differ."""
    e, out, page, text = graph
    every = _waits_at(e)
    for d in {_full(i, BASE) for i in _waiting_ids(text, BASE)[1]}:
        inside = {w for w in every if w[0] == d or w[0].startswith(d + ".")}
        assert inside and inside != every, d
        assert _waits_at(e, d) == inside, d


def test_a_dropped_waiting_list_turns_the_reach_check_red(graph):
    """Mutation control: the list under a party's waits dropped, or one direction's count removed."""
    e, out, page, text = graph
    lines = text.splitlines()
    i = next(k for k, ln in enumerate(lines) if re.fullmatch(r"\d+ wait on .+", ln)) + 1
    assert _unreached_waits(e, out, "\n".join(lines[:i] + lines[i + 1:]), BASE)
    lines[i] = re.sub(r", [^,]+ \(\d+\)", "", lines[i], count=1)
    assert _unreached_waits(e, out, "\n".join(lines), BASE)


def test_nothing_out_of_reach(graph):
    e, out, page, text = graph
    assert _unreached(out, text) == []
    assert "next_steps(root_id=<its id>)" in text and "get_task(<id>)" in text and "get_graph" in text
    marked = {m for ms in re.findall(r"^\w+\[(\w+)\]", text, re.M) for m in ms}
    assert {"X", "C"} <= marked, marked
    assert re.search(r"^CHECK-3:deadlines(×\d+)?(, [^:]+)?: ", text, re.M) and "their text: get_checks(<id>)" in text


@pytest.mark.parametrize("cut", ["a step", "the refuted PASS", "an offer's count", "a wait's count",
                                 "a wait that is no Dep", "a flagged id", "the retraction's call"])
def test_a_mutation_turns_the_check_red(graph, cut):
    e, out, page, text = graph
    lines = text.splitlines()
    bump = lambda m: f"{m.group(1)}{int(m.group(2)) + 1}{m.group(3)}"
    if cut == "a step":
        lines = [ln for ln in lines if not ln.startswith("validate ")]
    elif cut == "the refuted PASS":
        lines = [ln for ln in lines if ln != out["refuted_passes_note"]]
    elif cut == "an offer's count":
        i = next(i for i, ln in enumerate(lines) if re.fullmatch(r".+ \(\d+\)", ln))
        lines[i] = re.sub(r"^(.+ \()(\d+)(\))$", bump, lines[i])
    elif cut == "a wait that is no Dep":
        lines = [ln for ln in lines if " [children] ← " not in ln]
    elif cut == "a flagged id":
        i = next(i for i, ln in enumerate(lines) if ln.startswith("CHECK-3:deadlines"))
        lines[i] = re.sub(r", [^,{}]+$", "", lines[i])
    elif cut == "the retraction's call":
        lines = [ln.replace("remove_dependency", "a retraction") for ln in lines]
    else:
        i = next(i for i, ln in enumerate(lines) if re.fullmatch(r"\d+ wait on .+", ln))
        lines[i] = re.sub(r"^()(\d+)(.*)$", bump, lines[i])
    mutated = "\n".join(lines)
    assert mutated != text, f"the mutation of {cut} changed nothing"
    assert _unreached(out, mutated), f"{cut} dropped and the check stayed green"


def test_a_template_is_a_mark_only_where_its_variables_stand_in_the_line_and_other_text_is_verbatim():
    crits = ["a", "b"]
    s = {"task_id": "r.x", "name": "X", "action": "execute", "criteria": crits, "mine": True, "performed_by": "me",
         "flags": [], "unmet_checks": [], "parallel_ok": True}
    said = F.said("EXECUTE_LEAF", id="r.x", name="X", criteria=crits)
    out = {"complete": False, "steps": [
        {**s, "directive": said},
        {**s, "task_id": "r.z", "name": "Z", "directive": said},           # said of another node: not its template
        {**s, "task_id": "r.q", "directive": said},                        # …even under the same name
        {**s, "task_id": "r.v", "name": "V", "directive": str(said).replace("r.x", "r.v").replace("(X)", "(V)")},
        {**s, "task_id": "r.y", "name": "Y", "parallel_ok": False, "directive": F.said(
            "CARRY_ON", id="r.y", name="Y", parts="r.y.p1, r.y.p2", _parts=["r.y.p1", "r.y.p2"], _more=False)
            + " NOTE: something new"},
        {**s, "task_id": "r.w", "name": "W", "action": "validate", "directive": "SIGN something new", "extra": 7,
         "parallel_ok": False}],
        "something_new": {"k": 1}}
    text = frontier_digest(copy.deepcopy(out), "r")
    lines = text.splitlines()
    assert "execute[X] ∥ x  X  a, b" in lines
    assert f"execute ∥ z  Z  a, b — {said}" in lines
    assert f"execute ∥ q  X  a, b — {said}" in lines
    v = str(said).replace("r.x", "r.v").replace("(X)", "(V)")
    assert f"execute ∥ v  V  a, b — {v}" in lines, "words that only read like a template are not one"
    assert "execute[C] y  Y  a, b — parts p1, p2 | NOTE: something new" in lines
    assert "validate w  W  a, b — SIGN something new | extra=7" in lines
    assert "something_new: k 1" in lines


def _held_by_its_plan(e):
    """A child held by its parent's unreviewed plan (the Level-2 gate on)."""
    T.signal(e, "root", "ACCEPT", ME)


def _over_a_dead_child(e):
    """A whole delivered over a child that settled without passing: a wait that does not end by itself."""
    T.signal(e, "root", "ACCEPT", ME)
    for tid, state in (("root.kid", State.ESCALATED), ("root", State.VALIDATING)):
        t = e.graph.get_task(TaskId(tid))
        t.state, t.done_reason = state, (DoneReason.FAIL if state == State.ESCALATED else t.done_reason)
        e.graph.save_task(t)


@pytest.mark.parametrize("kind,staged,gate", [("plan", _held_by_its_plan, "1"), ("children", _over_a_dead_child, "0")])
def test_a_wait_that_is_no_producers_stands_as_it_is(monkeypatch, kind, staged, gate):
    """A wait no producer's PASS ends — on a plan, on children that may never pass — is said whole: the waiting id,
    its kind, why and what opens it; folded into a count, the check goes red."""
    monkeypatch.setenv("GFSO_L2_GATE", gate)
    splits_before_the_draft_gate(monkeypatch)     # …a split admitted as before its draft's review gated it: the held wait
    e = make_engine(validate_signals=True, state_timeout=0)
    e.start()
    T.create_task(e, "root", {"description": "a goal", "criteria": [criterion("c1", "C1 holds")]}, assignee=ME)
    T.decompose(e, "root", [{"task_id": "root.kid", "assignee": ME, "covers": ["c1"],
                             "spec": {"description": "the work", "criteria": [criterion("k", "K holds")]}}],
                accepted_risks=REGISTER)
    staged(e)
    e.wait_idle()
    out = TL.next_steps(e)
    e.stop()
    (w,) = [w for w in out["waiting"] if w["kind"] == kind]
    text = frontier_digest(out, BASE, ME)      # …ids outside the base: written whole, as `_unreached` reads them
    assert _unreached(out, text) == [], text
    assert f"{w['task_id']} [{kind}] ← " in text and w["why"] in text and w["opens_with"] in text, text
    folded = "\n".join(ln for ln in text.splitlines() if f" [{kind}] ← " not in ln)
    assert _unreached(out, folded), "a wait dropped and the check stayed green"


def test_ids_outside_the_root_and_without_one_are_whole():
    out = {"complete": False, "steps": [], "waiting": [
        {"task_id": "root.a.b", "waits_on": ["9f3c2a7e1b", "root.c"], "kind": "children", "why": "w", "opens_with": "o"}]}
    assert "a.b [children] ← 9f3c2a7e1b, c: w — opens with: o" in frontier_digest(out, None).splitlines()
    assert "b [children] ← 9f3c2a7e1b, root.c: w — opens with: o" in frontier_digest(out, "root.a").splitlines()


def test_a_refusal_stays_what_it_is():
    refused = {"error": "no such project", "refused": True}
    assert frontier_digest(dict(refused), "root") == refused


def test_the_page_reads_the_same_json(graph):
    e, out, page, text = graph
    before = copy.deepcopy(out)
    frontier_digest(out, BASE)
    assert out == before, "the digest wrote into the answer it read"
    served = TestClient(create_app(e)).post("/api/run/next_steps", json={"root_id": BASE}).json()
    assert {s["task_id"]: s for s in served["steps"]} == {s["task_id"]: json.loads(json.dumps(s, default=str))
                                                          for s in out["steps"]}
    assert served["waiting"] == json.loads(json.dumps(out["waiting"], default=str))



FOUND = "undecided: [root.d.p.k] the review named an obligation its pinned checks do not decide, said in full ({})"


def _plans_with_findings(monkeypatch, wholes: int, kids: int, findings: int):
    """root → 3 directions → `wholes` wholes each → `kids` parts each, and every plan's Level-2 review left `findings`
    open: each part waits on its whole's plan, each whole owes closing its plan's gaps. The read, JSON and digest."""
    monkeypatch.setenv("GFSO_L2_GATE", "0")
    splits_before_the_draft_gate(monkeypatch)
    e = make_engine(validate_signals=True, state_timeout=0)
    e.start()
    T.create_task(e, "root", {"name": "R", "description": "goal", "criteria": [criterion("c", "C holds")],
                              "accepted_risks": REGISTER}, assignee=ME)
    e.wait_idle()
    split = lambda parent, ids, crit, days: _split(e, parent, {i: (f"Node {i}", _in(days)) for i in ids}, crit)
    split("root", dirs := [f"root.d{j}" for j in range(3)], "c", 80)
    for d in dirs:
        split(d, ws := [f"{d}.w{g}" for g in range(wholes)], f"k_{d.replace('.', '_')}", 70)
        for w in ws:
            split(w, [f"{w}.part_{i}" for i in range(kids)], f"k_{w.replace('.', '_')}", 60)
    left = [FOUND.format(i) for i in range(findings)]
    monkeypatch.setattr("gfso.engine._l2_undischarged", lambda graph, node: left)
    monkeypatch.setenv("GFSO_L2_GATE", "1")
    out = TL.next_steps(e, root_id="root")
    return e, out, frontier_digest(out, "root", ME)


def _a_kinds_reach(e, text: str, base: str, kind: str, ids: set) -> list[str]:
    """Every wait of `kind` (`ids`), reachable from the digest read under `base`: by id under its group, or counted under
    a direction whose own read reaches it so; a count that is not the JSON's, a miss."""
    lines, listed, counted = text.splitlines(), set(), {}
    for k, ln in enumerate(lines):
        if re.fullmatch(rf"\d+ \[{kind}\]( ← .+)?", ln):
            for body in (b.strip() for b in lines[k + 1:k + 3] if b.startswith("  ")):
                _read_list(body, base, got := {}, counted)
                listed |= set(got)
    miss = [f"{d} counted {n}" for d, n in counted.items() if n != sum(i.startswith(d + ".") for i in ids)]
    for d in counted:
        under = {i for i in ids if i.startswith(d + ".")}
        miss += _a_kinds_reach(e, frontier_digest(TL.next_steps(e, root_id=d), d, ME), d, kind, under)
        listed |= under
    return miss + sorted(ids - listed)


def _held(out) -> set:
    return {w["task_id"] for w in out["waiting"] if w["kind"] == "plan"}


def test_the_waits_and_a_reviews_findings_cost_nothing_past_their_counts(monkeypatch):
    """Parts held by their wholes' plans, and those plans' open Level-2 findings, grow; the digest does not: the waits
    are said once per kind and what they wait on — a kind of several past the bound counted per direction, each
    direction's read reaching its own by id — and a review's findings are their count and the call that lists them, in a
    step's directive and a wait's why alike. The JSON keeps every finding's words. Red on 3a283e76: each plan wait a
    line carrying every finding (the development graph's digest, 12-05: 218 waits, 79% of 343 KB)."""
    sizes = {}
    for wholes, kids, findings in ((2, 10, 100), (2, 10, 900), (6, 30, 100)):
        e, out, text = _plans_with_findings(monkeypatch, wholes, kids, findings)
        assert len(_held(out)) == 3 * wholes * kids, out["waiting"][:2]
        assert FOUND.format(findings - 1) in json.dumps(out, ensure_ascii=False, default=str), "the JSON keeps them"
        assert FOUND.format(0) not in text and f"d0.w0  Node root.d0.w0  k_root_d0_w0 — n {findings} | listed " \
            f"<{findings}, listed by get_review(<id>)>" in text, text
        assert _a_kinds_reach(e, text, "root", "plan", _held(out)) == [], _waiting(text)
        whole = frontier_digest(TL.next_steps(e, root_id="root.d0.w0"), "root.d0.w0", ME)    # …one plan, said whole
        assert FOUND.format(0) not in whole and re.search(r"^\d+ \[plan\] ← the plan of 'root.d0.w0': ", whole, re.M), whole
        sizes[wholes, kids, findings] = len(text.encode()), len(_waiting(text).encode()), len(whole.encode())
        e.stop()
    (few, few_w, one), (many_findings, _, one_many), (_, many_w, _) = sizes.values()
    assert abs(many_findings - few) <= 8 and abs(one_many - one) <= 8, sizes    # …the findings: the digests the same
    assert abs(many_w - few_w) <= 8, sizes             # …the waits: their section the same


@pytest.mark.parametrize("cut", ["the findings said whole", "the bound lifted"])
def test_a_digest_that_grows_with_the_waits_or_the_findings_turns_it_red(monkeypatch, cut):
    """Mutation controls: a `listed` list said as its words, or the bound on what is listed lifted — the size follows
    them."""
    if cut == "the findings said whole":
        whole = lambda items, call, own=None: "; ".join(map(str, items))
        monkeypatch.setattr(D, "_counted", whole)
        monkeypatch.setattr("gfso.mcp.text.counted", whole)     # …what every `Said` is counted by
        shapes, part = ((2, 10, 100), (2, 10, 900)), lambda text: text
    else:
        monkeypatch.setattr(D, "LISTED", 10 ** 9)
        shapes, part = ((2, 10, 100), (6, 30, 100)), _waiting
    sizes = []
    for shape in shapes:
        e, out, text = _plans_with_findings(monkeypatch, *shape)
        sizes.append(len(part(text).encode()))
        e.stop()
    assert sizes[1] - sizes[0] > 1000, sizes



def _held_steps(n: int, findings: int) -> dict:
    """`n` steps of acts held for their review, the way `tools._held_step` says them: half with `findings` left open in
    their review, half unread, each with its bound."""
    steps = []
    for i in range(n):
        tid, left = f"r.area.held_{i}", [FOUND.format(k) for k in range(findings)] if i % 2 else []
        missing = (F.said("REVIEW_UNANSWERED", id=tid, **F.listing("; ".join(left), left, f"get_review('{tid}')"))
                   if left else F.said("REVIEW_UNREAD", id=tid))
        steps.append({"task_id": tid, "name": f"Held {i}", "action": "review", "criteria": [], "mine": True,
                      "performed_by": ME, "persons": True, "parallel_ok": False, "open_findings": left,
                      "held": "a root's version", "directive": F.said("HELD_ON", kind="A ROOT'S VERSION", id=tid)
                      + missing + F.said("LANDS_SENT", id=tid) + F.said("UNTIL", until="2027-05-15T13:24")})
    return {"complete": False, "steps": steps}


def _per_step(text: str, k: int, n: int, more: str) -> float:
    return (len(more.encode()) - len(text.encode())) / (n - k)


def test_a_readers_own_held_acts_are_counted_by_kind_each_read_by_its_review():
    """A held act of the reader's own is counted under its kind, its id written once among them, `get_review` its read:
    the same for its tenth as for its fortieth, nothing of its findings or its template's words (the dev graph, 12-07:
    37 of 52 own steps, 12 KB of every read; red on 05adc857: every step carried the template's 400-900 characters)."""
    held = lambda n: frontier_digest(_held_steps(n, 50), "r", ME)
    text = held(40)
    assert "# held acts of yours (40)" in text and "get_review(<id>)" in text, text
    assert all(f"held_{i}" in text for i in range(40)), text
    # …each said in its directive's own words, its calls on the held act (`draft=true`), its bound kept (critic over
    # b337fc41: a second wording sent `review_decomposition(<id>)` to the node as it stands)
    lifted = F.said("LANDS_SENT", id="<id>") + F.said("UNTIL", until="2027-05-15T13:24")
    unread = F.SAYS["REVIEW_UNREAD"].format(id="<id>") + lifted
    open_ = F.SAYS["REVIEW_UNANSWERED"].format(id="<id>", listed="<its list: get_review('<id>')>") + lifted
    assert f"{unread.strip()}, a root's version (20): area.{{" in text, text
    assert f"{open_.strip()}, a root's version (20)" in text, text
    assert "review_decomposition('<id>', draft=true)" in text and "<why>, draft=true)" in text, text
    assert "Until 2027-05-15T13:24: then it is let go." in text, text
    assert FOUND.format(0) not in text and "IS HELD" not in text, text
    assert _per_step(held(10), 10, 40, text) <= 12, _per_step(held(10), 10, 40, text)


def test_a_plans_gaps_to_close_cost_each_whole_its_own_parts(monkeypatch):
    """The same over the engine's own steps: wholes whose plans' reviews left findings open — "CLOSE THE PLAN GAPS"
    said once, each whole its line."""
    sizes = {}
    for wholes in (2, 6):
        e, out, text = _plans_with_findings(monkeypatch, wholes, 2, 100)
        gaps = sum(s["directive"].startswith("CLOSE THE PLAN GAPS") for s in out["steps"])
        assert text.count("One reason can answer several") == 1 and gaps >= 3 * wholes, text
        assert _unreached(out, text, base="root") == [], _unreached(out, text, base="root")
        sizes[wholes] = gaps, len(text[:text.index("\n# waiting")].encode())
        e.stop()
    (g2, s2), (g6, s6) = sizes.values()
    assert (s6 - s2) / (g6 - g2) <= 200, sizes


def test_a_template_said_in_every_step_turns_the_per_step_check_red(monkeypatch):
    """Mutation control: the template no longer a mark — its words back on every step."""
    monkeypatch.delitem(D.STANDS, "CLOSE_GAPS")
    with pytest.raises(AssertionError):
        test_a_plans_gaps_to_close_cost_each_whole_its_own_parts(monkeypatch)


def test_held_acts_said_step_by_step_turn_the_count_red(monkeypatch):
    """Mutation control: the reader's held acts not counted by kind — each said as a step again."""
    monkeypatch.setattr(D._Digest, "counts_held", False)
    with pytest.raises(AssertionError):
        test_a_readers_own_held_acts_are_counted_by_kind_each_read_by_its_review()
