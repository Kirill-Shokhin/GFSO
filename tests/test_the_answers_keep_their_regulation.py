"""The answers keep their regulation: `docs/door_answers.md` states the form, the fields and the budget of every answer
type with its reason, and every verb's answers, rendered at the agents' door over a graph of the development graph's
size, keep them.

The person, on the regulation as it converged (12-09): «док должен быть обоснованием и регламентом. если что то меняется
- меняется и в нем. по сути как канон только для ответов системы иначе через 3 месяца у тебя опять 99 команд будут
давать суммарно 10к символов и одна новая 100к»; «главное чтобы не было сейчас пропущенных команд». So this check
fails where an answer passes its form's budget, where a verb of the door has no type in the document, and where an
answer carries a field the document does not name — every verb, read and move, its sections and its refusals.

Mutation controls: a verb dropped from the document's table; a form's budget lowered under what it answers; a field
said that no row names (each red)."""
from __future__ import annotations

import importlib
import os
import re
import time
import subprocess
import sys
import threading
from types import SimpleNamespace
from pathlib import Path

import anyio
import pytest
from mcp.shared.memory import create_connected_server_and_client_session
from mcp.types import Implementation

import gfso.mcp.server as S
from gfso.mcp import text as X
from gfso import tools as T, tools_llm as TL
from gfso.config import Principal
from gfso.engine.validation import HELD_AT_START, DraftUnreviewed
from gfso.mcp.server import create_server
from gfso.runtime import ProjectRegistry
from gfso.config import agent_id
from gfso.decompose import artifact as A, planning
from gfso.decompose.build import build_graph_live
from tests.support import criterion
from tests.support import make_engine
from tests.test_a_plan_s_answer_holds_its_text import GOAL, home, planner  # noqa: F401
from tests.test_an_over_strict_goal_is_repaired_at_the_goal import COUNTS, STRICT, Model, fold, plan_of, turns
from tests.test_the_go_only_adds_to_the_plan import _plan
from tests.test_the_agents_door_discloses_like_the_page import (F, FAILED, FOUND, ME, PART, RISKS, TAKEN, Checker,
                                                                _child, dev_graph)

DOC = Path(__file__).resolve().parents[1] / "docs" / "door_answers.md"
C0 = f"c{F}_0"
#: a consumer of a producer not passed
LAST = 119


def _table(heading: str) -> list[list[str]]:
    """The rows of the table under `heading` in the document, each its cells."""
    text = DOC.read_text(encoding="utf-8")
    at = text.index(f"\n## {heading}\n")
    rows = []
    for ln in text[at:].split("\n")[2:]:
        if ln.startswith("## "):
            break
        if ln.startswith("|") and not set(ln) <= set("|-: "):
            rows.append([c.strip() for c in ln.strip().strip("|").split("|")])
    return rows[1:]


def _regulation() -> tuple[dict, dict]:
    """({verb: type}, {form: (type, budget, fields)}) as the document states them."""
    assert DOC.exists(), f"{DOC} is the regulation of the door's answers, tracked in the repository"
    types = {v: t for v, t in _table("Each verb's type")}
    forms = {f: (t, b, {x.strip() for x in fields.split(",")}) for f, t, b, fields in _table("The forms")}
    return types, forms


def budget(expr: str, units: dict) -> int:
    """`N + M per unit + …` over the units an answer holds."""
    terms = [t.strip() for t in expr.replace(",", "").split("+")]
    total = 0
    for t in terms:
        m = re.fullmatch(r"(\d+)(?: per (\w+))?", t)
        assert m, f"a budget the document writes as {expr!r} reads no term {t!r}"
        total += int(m[1]) * (units.get(m[2], 0) if m[2] else 1)
    return total


#: each argument a verb of the door requires, by its name: every verb is called with these, its moves on a part no read
#: below reads (`MOVED`)
MOVED = PART(65)
ARGS = {"task_id": MOVED, "parent_id": MOVED, "children": [_child(65)], "root_id": MOVED, "from_id": PART(59),
        "to_id": PART(60), "child_id": PART(61), "criterion_name": "g", "criterion": "x", "why": "it reads what it names",
        "signal": "ACCEPT", "verdict": "FAIL", "text": "a defect", "report_id": "tr-1", "how": "fixed",
        "agent_id": "x-1", "kind": "llm-executor", "accepted_risks": RISKS, "scope": ["x"], "criteria": [criterion("z")],
        "assignee": "bob", "spec": {"description": "x", "criteria": [criterion("x")]}, "name": "", "project": "p"}


def _schemas(where) -> dict:
    """Every verb the door serves over `where`, by its input schema — the door's own, never a list written here."""
    async def listed():
        return {t.name: t.inputSchema for t in await create_server(where).list_tools()}
    return anyio.run(listed)


def _verbs(where) -> dict:
    """Every verb the door serves, with the arguments it requires (`ARGS`): a verb it gains is called here unwritten."""
    return {v: {k: ARGS[k] for k in sch.get("required", ()) if k in ARGS} for v, sch in _schemas(where).items()}


#: the reads beside each verb's own call: their sections, their other outcomes, a refusal of a read
READS_TOO = [
    ("next_steps", {}), *[("next_steps", {"section": s}) for s in
                          ("steps", "held", "taken", "offered", "waiting", "person", "challenge", "refuted", "flags",
                           "others", "nonsense")],
    ("get_task", {"task_id": FAILED}), ("get_task", {"task_id": "root"}), ("get_task", {"task_id": "no_such_node"}),
    *[("get_task", {"task_id": FAILED, "section": s}) for s in
      ("spec", "criteria", f"criteria/{C0}", f"criteria/{C0}/checks", "parts", "deps", "register", "history",
       "history/1", "block", "nonsense")],
    ("get_task", {"task_id": PART(LAST), "section": "deps"}),
    ("get_task", {"task_id": PART(F + 1), "section": "challenge"}), ("get_task", {"task_id": "root", "section": "parts"}),
    ("project", {"task_id": "root"}), ("claim_drift", {"task_id": FAILED}), ("probe_inputs", {"task_id": FAILED}),
    ("get_review", {"task_id": "root"}), ("get_review", {"task_id": PART(FOUND)}),
    ("get_review", {"task_id": PART(FOUND), "section": "findings"}), ("get_review", {"task_id": "root", "whole": True}),
    ("get_review", {"task_id": "root", "section": "review"}),
    ("get_verdict", {"task_id": FAILED}), ("get_verdict", {"task_id": FAILED, "criterion": C0}),
    ("get_verdict", {"task_id": PART(50)}),
    ("available_actions", {"task_id": FAILED}), ("get_graph", {}), ("get_graph", {"root_id": "root"}),
    ("get_checks", {"task_id": "root"}), ("list_holes", {}), ("tech_reports", {}), ("usage", {}),
    ("usage", {"detail": True}), ("metrics", {}), ("metrics", {"section": "means"}), ("list_agents", {}),
    ("canon", {"section": "12.4"}), ("protocol", {}), ("act_as", {}),
]


def _accepted(e, tmp) -> list:
    """Each verb's call that its door accepts, in the order the graph allows them — the steps that ready one made
    beside the door; the plan verbs answer in their own case (`test_a_plan_is_said_whole`)."""
    spec = lambda i: {**{k: v for k, v in T.get_task(e, PART(i)).items() if k in ("name", "description", "criteria")},
                      "accepted_risks": RISKS}
    for git in (["init", "-q"], ["add", "-A"], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "start"]):
        subprocess.run(["git", *git], cwd=tmp, check=True)
    T.signal(e, PART(58), "ACCEPT", ME)
    T.signal(e, PART(58), "DELIVER", ME, result="built", self_validation="PASS")
    T.signal(e, PART(57), "ACCEPT", ME)
    T.signal(e, PART(57), "DELIVER", ME, result="built")
    e.wait_idle()
    return [
        ("record_verdict", {"task_id": PART(57), "verdict": "FAIL", "failed_criteria": ["c57_0"],
                            "observed": {f"c57_{j}": f"ran `check c57_{j}`: " + ("exit 1" if j == 0 else "it holds")
                                         for j in range(12)}}),
        ("signal", {"task_id": PART(58), "signal": "PASS"}),        # …answered by the reminder, then confirmed
        ("signal", {"task_id": PART(58), "signal": "PASS", "confirm": True}), ("reopen", {"task_id": PART(58)}),
        ("revise", {"task_id": PART(56), "spec": {**spec(56), "description": "said anew"}}),
        ("dispute_finding", {"task_id": PART(FOUND), "criterion": f"c{FOUND}_0", "draft": True,
                             "why": f"the pinned check of c{FOUND}_p reads the very output c{FOUND}_0 names"}),
        ("register_agent", {"agent_id": "x-1", "kind": "llm-executor", "workdir": str(tmp)}),
        ("validate_result", {"task_id": PART(64)}),     # …a check of its tree already running (`validating`)
        ("set_mode", {"l2_gate": False}),
        ("decompose", {"parent_id": PART(1), "children": [{**_child(1), "task_id": f"{PART(1)}.p"}],
                       "accepted_risks": RISKS}),
        ("create_task", {"task_id": f"{PART(1)}.q", "parent_id": PART(1), "covers": ["c1_1"],
                         "spec": {"description": "a part", "accepted_risks": RISKS, "criteria": [criterion("cc")]}}),
        ("map_criterion", {"parent_id": PART(1), "child_id": f"{PART(1)}.q", "criterion_name": "c1_2"}),
        ("add_dependency", {"from_id": PART(66), "to_id": PART(67)}),
        ("set_mode", {"l2_gate": True}),
        ("signal", {"task_id": PART(50), "signal": "ACCEPT"}), ("signal", {"task_id": PART(51), "signal": "DELIVER",
                                                                          "result": "r"}),
        ("signal", {"task_id": PART(LAST), "signal": "ACCEPT"}), ("signal", {"task_id": "root", "signal": "ACCEPT"}),
        ("edit_criteria", {"task_id": PART(53), "criteria": [criterion("z")]}),
        ("edit_scope", {"task_id": PART(54), "scope": ["x"]}),
        ("edit_accepted_risks", {"task_id": PART(55), "accepted_risks": RISKS}),
        ("reassign", {"task_id": PART(62), "assignee": "bob"}),
        ("remove_dependency", {"from_id": PART(66), "to_id": PART(67)}),
        ("set_checker", {"task_id": PART(63), "checker": "validator"}), ("tech_report", {"text": "a defect"}),
        ("resolve_report", {"report_id": "tr-1", "how": "fixed"}), ("stop_project", {}), ("start_project", {}),
        ("unregister_agent", {"agent_id": "x-1"}),
        ("review_decomposition", {"task_id": PART(TAKEN + 3), "draft": True}), ("critique", {"task_id": FAILED}),
        ("auto_decompose", {"root_id": PART(22), "land": True}),
    ]


#: the forms an answer of the sweep is not its verb's accepted one by
NOT_ACCEPTED = {"refusal", "not recorded"}


class Seen:
    """Each answer the door rendered: (verb, record, arguments, whole, section)."""

    def __init__(self, monkeypatch):
        self.calls = []
        real = S.answer_text

        def spy(verb, out, args=None, whole=False, section=""):
            said = real(verb, out, args, whole, section)
            self.calls.append((verb, out, dict(args or {}), whole, section, said))
            return said
        monkeypatch.setattr(S, "answer_text", spy)


def _door(where, calls) -> None:
    async def go():
        async with create_connected_server_and_client_session(create_server(where)._mcp_server) as c:
            for verb, args in calls:
                await c.call_tool(verb, args)
    anyio.run(go)


@pytest.fixture(scope="module")
def dev(tmp_path_factory):
    e, mp = dev_graph(tmp_path_factory)
    yield e
    e.stop()
    mp.undo()


#: the fields any answer may carry beside its form's (the document): the person's lines, what waits for Start, a chat's
#: news, `none`
EVERY = {"say", "waits", "news", "none"}


def _check(seen: Seen) -> list:
    """Every answer seen against the regulation: what of it breaks it."""
    answer = getattr(importlib.import_module("gfso.mcp.text"), "answer", None)
    assert answer is not None, "no answer is said by a form of its type"
    types, forms = _regulation()
    broken = []
    for verb, out, args, whole, section, said in seen.calls:
        a = answer(verb, out, args, section, ME, whole)
        row = forms.get(a.form)
        if verb not in types or row is None or row[0] not in (types[verb], "any"):
            broken.append((verb, args, f"type {types.get(verb)}, form {a.form!r}: {row and row[0]}"))
            continue
        if extra := a.fields() - row[2] - EVERY:
            broken.append((verb, args, f"fields {sorted(extra)} not named by form {a.form!r}"))
        if len(said) > (room := budget(row[1], a.units) + a.units.get("say", 0) + len("none") * ("none" in a.fields())):
            broken.append((verb, args, f"{len(said)} chars past {a.form!r}'s {room}: {said[:300]}"))
        if said != a.text():
            broken.append((verb, args, "the door said other than its form"))
    return broken


def test_every_verb_of_the_door_has_its_type_in_the_document(tmp_path, monkeypatch):
    monkeypatch.setenv("GFSO_DATA_DIR", str(tmp_path))
    types, forms = _regulation()
    verbs = set(_schemas(ProjectRegistry()))
    assert verbs - set(types) == set(), f"verbs with no type in {DOC.name}"
    assert set(types.values()) <= {t for t, *_ in forms.values()}, "a type with no form"


def test_every_verb_is_answered_accepted_over_a_dev_scale_graph_in_its_form(dev, monkeypatch, tmp_path):
    """Each verb the door serves is called, its reads with their sections and its moves until the door accepts each —
    and every answer keeps its form: its type's, its fields named, its budget."""
    (tmp_path / "f.txt").write_text("a delivery")
    monkeypatch.setattr(S, "_principal_of", lambda ctx: Principal(ME, (ME,), "test", "test"))
    seen = Seen(monkeypatch)
    dev.wait_idle()
    verbs = _verbs(dev)
    with dev.validating_before_delivery(PART(64), "a tree", "a commit"):
        _door(dev, [*verbs.items(), *READS_TOO, *_accepted(dev, tmp_path)])
    answered = {v for v, *_ in seen.calls}
    accepted = {v for v, out, args, whole, section, said in seen.calls
                if X.answer(v, out, args, section, ME, whole).form not in NOT_ACCEPTED}
    assert set(verbs) - answered == set(), "a verb of the door was not answered in a form"
    assert set(verbs) - {"plan", "refine_plan"} - accepted == set(), [
        (v, a, said[:300]) for v, o, a, w, sec, said in seen.calls if v in set(verbs) - accepted]
    assert {"criterion", "held", "work", "move", "frontier section"} <= {X.answer(*c[:3], c[4], ME, c[3]).form
                                                                          for c in seen.calls}
    assert not (broken := _check(seen)), "\n".join(map(str, broken))
    dev.calls = seen.calls


def test_every_move_an_answer_names_is_one_the_door_takes(dev):
    """A lift named is a lift that works: every call an answer's text names, wherever it stands — a held act's advance,
    a ⊥'s lift, a consequence's, a wait's, the move entering names — and each step's call parse against the door's own
    schema of the verb."""
    schemas, calls = _schemas(dev), getattr(dev, "calls", None)
    assert calls, "the sweep made no call to read the moves named in"
    named = [m[0] for *_, said in calls for m in NAMED.finditer(said) if m[1] in schemas]
    named += [m[0] for *_, said in calls for m in CLI.finditer(said) if m[1] in schemas]
    steps = [T.lift_call(s["call"]).split(" · ")[0] for s in TL.next_steps(dev)["steps"] if s.get("call")]
    assert len(named) > 10 and steps, "no answer of the sweep named a move"
    assert not (wrong := [(c, why) for c in named + steps if (why := _unfit(c, schemas))]), wrong


#: a call an answer's text names: a verb of the door and its arguments, wherever it stands in the answer — and a verb
#: written as a command line's (`get_verdict n criterion=c`), which no door of the agents takes
NAMED = re.compile(r"\b([a-z_]+)\((?:[^()]|\([^()]*\))*\)")
CLI = re.compile(r"`([a-z_]+) [^`]*`")


def _args(args: str) -> list[str]:
    """A call's arguments as written, apart at the commas outside brackets, braces and parentheses."""
    out, depth, cur = [], 0, ""
    for ch in args:
        depth += (ch in "[{(<") - (ch in "]})>")
        if ch == "," and not depth:
            out.append(cur.strip())
            cur = ""
        else:
            cur += ch
    return [a for a in [*out, cur.strip()] if a]


def _unfit(c, schemas: dict) -> str:
    """What makes the call `c` one the door does not take: a command line's shape, no such verb, an argument written
    by its place or a value in prose, an argument it requires missing, one it does not have; "" where it takes it."""
    said = c if isinstance(c, str) else next(x for x in c if x)
    if not re.fullmatch(r"[a-z_]+\(.*\)", said):
        return "no call"
    verb, _, args = said.partition("(")
    args = _args(args[:-1])
    if positional := [a for a in args if not re.match(r"^\w+=", a) and a not in ("…", "...")]:
        return f"by its place: {positional}"
    if prose := [a for a in args if " " in (v := a.split("=", 1)[1]) and v[:1] not in "<[{'\""]:
        return f"a value in prose: {prose}"
    given = {a.split("=", 1)[0] for a in args}
    sch = schemas.get(verb)
    return ("no such verb" if sch is None else f"missing {set(sch.get('required', ())) - given}"
            if set(sch.get("required", ())) - given else f"unknown {given - set(sch['properties'])}"
            if given - set(sch["properties"]) else "")


def test_the_door_says_the_words_it_is_given_as_they_are():
    """The door parses no prose: a call written in someone's words — an executor's quoted reason — is said as it is,
    never rewritten into a complete-looking call (a `revise('n', …)` made `revise(task_id=n)` re-issues the contract
    unchanged); the engine writes its own moves named. And a part with nothing in it says no field: no empty `also:`."""
    words = "it cannot hold — revise('n', …) with the bound raised"
    assert X.answer("signal", {"refused": True, "error": words}, {}, "", ME).text() == f"refused · {words}"
    assert "also" not in X.answer("next_steps", {"complete": False, "steps": []}, {}, "", ME).text()


def test_a_call_the_door_would_not_take_is_found(dev):
    """Mutation control: a lift named with a positional argument, or with an argument the verb has not."""
    schemas = _schemas(dev)
    assert _unfit("set_checker(pg_n2)", schemas) and _unfit("validate_result(node=pg_n2)", schemas)
    assert _unfit("lift_nothing(task_id=x)", schemas) and not _unfit("set_checker(task_id=pg_n2)", schemas)
    assert _unfit("record the verdict yourself with what you observed", schemas) == "no call"
    assert _unfit("signal(task_id=n, signal=PASS or FAIL)", schemas) and _unfit("act_as('user')", schemas)
    assert _unfit("`get_verdict n criterion=c`", schemas) == "no call"


def test_a_verb_with_no_form_is_refused_even_where_its_call_is_refused(dev, monkeypatch):
    """No catch-all form, and none behind a refusal: a verb the regulation gives no form has no answer, whatever the
    door says of its call (the critic's mutations: `get_graph`, and `reopen` refused, taken out of the forms)."""
    with pytest.raises(KeyError):
        X.answer("a_verb_no_form_names", {"x": 1}, {})
    monkeypatch.setattr(S, "_principal_of", lambda ctx: Principal(ME, (ME,), "test", "test"))
    monkeypatch.delitem(X.FORMS, "get_graph")
    monkeypatch.delitem(X.FORMS, "reopen")
    seen = Seen(monkeypatch)
    _door(dev, [("get_graph", {}), ("reopen", {"task_id": PART(69)})])
    assert not {"get_graph", "reopen"} & {v for v, *_ in seen.calls}, "a verb with no form was said"


def test_the_project_verbs_keep_their_form(tmp_path, monkeypatch):
    monkeypatch.setenv("GFSO_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(S, "_principal_of", lambda ctx: Principal(ME, (ME,), "test", "test"))
    seen = Seen(monkeypatch)
    _door(ProjectRegistry(), [("use_project", {"project": "p1"}), ("use_project", {"project": "p2"}),
                              ("list_projects", {}), ("act_as", {}), ("delete_project", {"project": "p1"}),
                              ("use_project", {})])
    assert {v for v, *_ in seen.calls} >= {"use_project", "list_projects", "delete_project"}, seen.calls
    assert not (broken := _check(seen)), "\n".join(map(str, broken))


def test_a_plan_is_said_whole_and_while_written_says_where(home, monkeypatch):
    """The plan verbs' accepted answers: `writing` while the plan is written, the plan form once it is."""
    monkeypatch.setattr(S, "_principal_of", lambda ctx: Principal(ME, (ME,), "test", "test"))
    seen = Seen(monkeypatch)
    e = make_engine()

    async def go():
        async with create_connected_server_and_client_session(create_server(e)._mcp_server) as c:
            for verb, args in (("plan", {"request": GOAL}), ("refine_plan", {})):
                if verb == "refine_plan":
                    args = {"plan": next(o["path"] for v, o, *_ in seen.calls if o.get("path")), "note": "a note"}
                while "\nwriting · " in "\n" + "".join(x.text for x in (await c.call_tool(verb, args)).content):
                    await anyio.sleep(0.01)
    anyio.run(go)
    forms = {X.answer(*c[:3], c[4], ME, c[3]).form for c in seen.calls}
    assert {"writing", "plan"} <= forms, forms
    assert not (broken := _check(seen)), "\n".join(map(str, broken))


def test_a_move_the_engine_did_not_take_is_not_recorded(monkeypatch):
    """The `not recorded` form, met where the engine takes no move: it is stopped."""
    monkeypatch.setattr(S, "_principal_of", lambda ctx: Principal(ME, (ME,), "test", "test"))
    e = make_engine()
    e.start()
    T.create_task(e, "root", {"description": "a goal", "accepted_risks": RISKS, "criteria": [criterion("g")]}, ME)
    e.wait_idle()
    e.stop()
    seen = Seen(monkeypatch)
    _door(e, [("signal", {"task_id": "root", "signal": "ACCEPT"})])
    assert [X.answer(*c[:3], c[4], ME, c[3]).form for c in seen.calls] == ["not recorded"], seen.calls
    assert not (broken := _check(seen)), "\n".join(map(str, broken))


def test_the_persons_lines_and_a_chats_news_ride_every_path():
    """One place says them: `say` first and `news` last on a refusal, an act held, a move not recorded, a section, a
    record's parts listed, as on any other answer."""
    extra = {"say": "tell the person, whose goal it is", "news": "the run is stopped"}
    for verb, out, section, whole in (
            ("signal", {"accepted": False, "error": "DELIVER is not admitted"}, "", False),
            ("decompose", {"held": True, "refused": True, "node": "n", "kind": "a split's admission"}, "", False),
            ("signal", {"undecided": True, "why": "send it again"}, "", False),
            ("get_task", {"id": "n", "name": "N", "state": "OFFERED", "criteria": []}, "spec", False),
            ("get_review", {"task_id": "n", "review": {"x": "y" * 90}}, "", True),
            ("next_steps", {"complete": False, "steps": []}, "refuted", False)):
        said = X.answer(verb, {**out, **extra}, {"task_id": "n"}, section, ME, whole).text().split("\n")
        assert said[0] == f"say: {extra['say']}" and said[-1] == f"news: {extra['news']}", (verb, said)


def test_every_example_of_the_document_is_what_the_door_says(doc_graph):
    """The document is the mirror: each of its example blocks is a case, answered through the door, said exactly — the
    run's clock aside; a block of no case, or a code block that is no example, is refused."""
    doc = DOC.read_text(encoding="utf-8")
    fences = re.findall(r"^```(.*)$", doc, re.M)
    assert all(f in ("", "types") or f.startswith("answer ") for f in fences), fences
    examples = EXAMPLE.findall(doc)
    assert len(examples) >= 20, "the document shows no answer of the door"
    same = lambda t: CLOCK.sub("MM-DD hh:mm", t)
    wrong = [(case, said, doc_graph.said.get(case)) for case, said in examples
             if case not in doc_graph.said or same(said) != same(doc_graph.said[case])]
    assert not wrong, "\n\n".join(f"{c}:\n--- the document\n{d}\n--- the door\n{s}" for c, d, s in wrong)


def test_every_form_and_field_of_the_document_has_an_example(doc_graph):
    """The mirror holds every form and every field of it: each form of the table is said by an example block of the
    document, and each field its row names is said in one of them — so a change of any form's or field's text is a change
    of an example, red until the document says it too (a critic changed «plan review off» and stayed green)."""
    _, forms = _regulation()
    shown: dict = {}
    for case, _ in EXAMPLE.findall(DOC.read_text(encoding="utf-8")):
        shown.setdefault(doc_graph.forms.get(case), set()).update(doc_graph.fields.get(case) or ())
    assert not (missing := set(forms) - set(shown)), f"forms with no example in {DOC.name}: {sorted(missing)}"
    unsaid = {f: sorted(rest) for f, row in forms.items() if (rest := row[2] - shown[f] - UNSHOWN.get(f, set()))}
    assert not unsaid, f"fields no example of {DOC.name} says: {unsaid}"
    unnamed = {f: sorted(rest) for f, said in shown.items() if (rest := said - forms[f][2] - EVERY)}
    assert not unnamed, f"fields an example of {DOC.name} says that its form's row does not name: {unnamed}"
    # …and the list only shrinks: a field an example says is no longer listed
    assert not (said := {f: sorted(UNSHOWN[f] & shown.get(f, set())) for f in UNSHOWN if UNSHOWN[f] & shown.get(f, set())}), \
        f"fields UNSHOWN lists that an example says — take them off the list: {said}"


#: what no example of the document's graph says yet, by form, each with why — a state that graph does not reach. A list
#: that only shrinks (`test_every_form_and_field_of_the_document_has_an_example`).
UNSHOWN = {
    # …a go refused, a criterion the person never asked for: an authoring's own
    "plan": {"beyond", "consequence", "criteria", "refused_by_the_go"},
    "held": {"until"},                                      # …an act kept to a bound the graph's held acts are not
    "work": {"verdict", "failed", "consequence"},           # …a validator's run over a committed tree
    "checks": {"inputs"},                                   # …a check that reads files of its own
    "drift": {"checks_no_longer_run"},                      # …a check lifted below a node
    "review": {"admitted"},                                 # …a review admitting execution, read beside a held act
    "findings": {"part"},                                   # …a finding sitting on a part its key does not name
    "verdict": {"stale"},                                   # …a re-delivery over a recorded verdict
    "party": {"advice", "lift", "mode", "newer", "projects"},   # …moves owed elsewhere, a mode, a newer server
    "metrics": {"alarm", "calls_person"},                   # …a run's alarms
    "frontier": {"status"},                                 # …a root accepted, or a run stuck
    "graph": {"mode"},                                      # …a project under a mode
}


def test_a_budget_past_its_answer_turns_the_check_red(dev, monkeypatch):
    """Mutation control: the node form's budget lowered under a node's first read — the check names it."""
    seen = Seen(monkeypatch)
    _door(dev, [("get_task", {"task_id": FAILED})])
    types, forms = _regulation()
    monkeypatch.setattr(sys.modules[__name__], "_regulation",
                        lambda: (types, {**forms, "node": (forms["node"][0], "5", forms["node"][2])}))
    assert any("past 'node'" in b[2] for b in _check(seen))


# ── the document's examples, each a case answered through the door ──────────────────────────────────────────────────

#: the run's own home, and a writing's handle, as the document writes them
DATA, HANDLE = "<data>", re.compile(r"\b(plan|refine_plan|auto_decompose)-[0-9a-f]{6,}\b")
#: a stamp of the run's own clock, as an answer says it and as the document writes it
CLOCK = re.compile(r"\b\d\d-\d\d \d\d:\d\d\b")
#: an example of the document: a block ```answer <case> holding the answer exactly as the door says it
EXAMPLE = re.compile(r"^```answer (\S+)\n(.*?)\n```$", re.M | re.S)
#: the criteria the page draws on the document's node of engineering's
PAGE = [criterion("fast_live"), criterion("reads_first", "only visible nodes are fetched at open",
                                          asked="«чтение ноды - 150 символов»"), criterion("one_read")]


def _doc_part(i: int, who: str = ME, crits=None, **kw) -> dict:
    return {"task_id": f"op.pg_n{i}", "assignee": who, "covers": ["g"], **kw,
            "spec": {"name": f"Part {i}", "description": f"part {i}", "accepted_risks": RISKS,
                     "criteria": crits or [criterion(f"c{i}")]}}


def _held(i: int) -> dict:
    """A split of one part of `op.pg_n<i>`, as its decomposer sends it."""
    return {"parent_id": f"op.pg_n{i}", "accepted_risks": RISKS, "children": [
        {"task_id": f"op.pg_n{i}.p", "assignee": ME, "covers": [f"c{i}"],
         "spec": {"description": "a part", "accepted_risks": RISKS, "criteria": [criterion(f"c{i}_p")]}}]}


def _reviewed(e, node: str, about: set, fails=(), act=None) -> None:
    """`node`'s act held for its review, its review made: sufficient but on what `fails`."""
    if act is not None:
        with pytest.raises(DraftUnreviewed):
            act()
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(TL, "llm_factory", lambda *a, **k: Checker(about, fails))
        TL.review_decomposition(e, node, draft=True)


class DocGraph:
    """The document's graph, `op` split into eight parts, in a project of its own; each case answered at the door as
    the party it names, in the order the document's steps need."""

    def __init__(self, reg, e):
        self.reg, self.e, self.said, self.forms, self.fields = reg, e, {}, {}, {}

    def say(self, case: str, verb: str, who: str = ME, idle: bool = True, project: str = "doc", **args) -> str:
        """`verb` answered at the door as `who` — `idle`: once the engine has applied what is sent before it —: what it
        said, and the form it said it in."""
        S._principal_of = lambda ctx: Principal(who, (who,), "test", "test")
        if idle:
            self.e.wait_idle()
        real, forms = S.answer_text, []

        def spy(v, out, a=None, whole=False, section=""):
            forms.append(X.answer(v, out, a or {}, section, who, whole))
            return real(v, out, a, whole, section)
        S.answer_text = spy
        try:
            said = _door_said(self.reg, verb, {**args, "project": project})
            # …the run's own home, as the document writes it
            home = os.environ["GFSO_DATA_DIR"]
            said = said.replace(home, DATA).replace(home.replace("\\", "/"), DATA)
            said = re.sub(re.escape(DATA) + r"[\\/\w.-]*", lambda m: m[0].replace("\\", "/"), said)
            self.said[case] = HANDLE.sub("<handle>", said)
        finally:
            S.answer_text = real
        self.forms[case], self.fields[case] = forms[-1].form, forms[-1].fields()
        return self.said[case]


def _door_said(where, verb: str, args: dict) -> str:
    """`verb`'s answer at the door to a code client — a chat client's news is its own case."""
    async def go():
        async with create_connected_server_and_client_session(
                create_server(where)._mcp_server, client_info=Implementation(name="claude-code", version="1")) as c:
            return "".join(x.text for x in (await c.call_tool(verb, args)).content)
    return anyio.run(go)


def _doc_graph(reg) -> DocGraph:
    e = reg.engine("doc")
    root = lambda: (T.create_task(e, "op", {"name": "Operational", "description": "the goal", "accepted_risks": RISKS,
                                            "criteria": [criterion("g")]}, ME), e.wait_idle())
    root()
    _reviewed(e, "op", {"g"})
    root()
    T.signal(e, "op", "ACCEPT", ME)
    e.wait_idle()
    parts = [_doc_part(1), _doc_part(2, deps=[{"from": "op.pg_n1", "glue": "reads it"}]), _doc_part(3), _doc_part(4),
             _doc_part(5, "engineering", PAGE), _doc_part(6), _doc_part(7), _doc_part(8)]
    _reviewed(e, "op", {"g", "c1", "c2", "c3", "c4", "fast_live", "reads_first", "one_read", "c6", "c7", "c8"},
              act=lambda: T.decompose(e, "op", parts, accepted_risks=RISKS))
    T.decompose(e, "op", parts, accepted_risks=RISKS)
    e.wait_idle()
    d = DocGraph(reg, e)
    d.say("enter", "use_project", project="doc")
    d.say("accepted", "signal", task_id="op.pg_n6", signal="ACCEPT")
    d.say("cannot_start", "signal", task_id="op.pg_n2", signal="ACCEPT")
    d.say("refused", "signal", task_id="op.pg_n7", signal="DELIVER", result="r")
    T.signal(e, "op.pg_n8", "CANCEL", ME)          # …its criterion is every other part's too: it uncovers nothing
    d.say("taken", "signal", "engineering", task_id="op.pg_n5", signal="ACCEPT")
    d.say("delivered", "signal", "engineering", task_id="op.pg_n5", signal="DELIVER", result="built")
    e.record_exec_verdict("op.pg_n5", "FAIL", ["one_read", "reads_first"], "instrument", per_criterion=[
        {"criterion": c, "verdict": v, "behaviours": [f"{c} holds"], "evidence": ev,
         **({"probe": {"command": f"check {c}"}} if v == "fail" else {})} for c, v, ev in (
            ("fast_live", "pass", "ran `check fast_live`: exit 0"),
            ("reads_first", "fail", "ran `check reads_first`: 41 fetched, 3 expected"), ("one_read", "undecidable", ""))])
    d.say("node", "get_task", task_id="op.pg_n5")
    d.say("criterion", "get_task", task_id="op.pg_n5", section="criteria/reads_first")
    d.say("checks", "get_task", task_id="op.pg_n5", section="criteria/reads_first/checks")
    d.say("history", "get_task", task_id="op.pg_n5", section="history")
    d.say("verdict_fail", "get_verdict", task_id="op.pg_n5")
    d.say("verdict_evidence", "get_verdict", task_id="op.pg_n5", criterion="reads_first")
    d.say("verdict_never", "get_verdict", task_id="op.pg_n7")
    T.signal(e, "op.pg_n6", "DELIVER", ME, result="built")
    d.say("verdict_no_report", "get_verdict", task_id="op.pg_n6")
    for i in (1, 3, 4):
        T.signal(e, f"op.pg_n{i}", "ACCEPT", ME)
    d.say("held_review", "decompose", **_held(3))
    _reviewed(e, "op.pg_n4", {"c4", "c4_p"}, {"c4"}, act=lambda: T.decompose(e, **_held(4)))
    d.say("review_held", "get_review", task_id="op.pg_n4")
    d.say("findings", "get_review", task_id="op.pg_n4", section="findings")
    _reviewed(e, "op.pg_n1", {"c1", "c1_p"}, act=lambda: T.decompose(e, **_held(1)))
    d.say("review_answered", "get_review", task_id="op.pg_n1")
    d.say("node_parts", "get_task", task_id="op")
    d.say("frontier", "next_steps", root_id="op")
    d.steps = {who: T.next_steps(e, None, who)["steps"] for who in (ME, "engineering")}    # …as the frontier stood
    d.say("frontier_held", "next_steps", root_id="op", section="held")
    d.say("section_empty", "next_steps", root_id="op", section="refuted")
    d.say("metrics", "metrics")
    # …and every other form, each by a case of its own (`test_every_form_of_the_document_has_an_example`)
    d.say("projection", "project", task_id="op")
    d.say("spec", "get_task", task_id="op.pg_n5", section="spec")
    d.say("criteria", "get_task", task_id="op.pg_n5", section="criteria")
    d.say("parts", "get_task", task_id="op", section="parts")
    d.say("deps", "get_task", task_id="op.pg_n2", section="deps")
    d.say("register", "get_task", task_id="op.pg_n5", section="register")
    d.say("entry", "get_task", task_id="op.pg_n5", section="history/1")
    d.say("drift", "claim_drift", task_id="op.pg_n5")
    d.say("record_section", "get_review", task_id="op.pg_n4", whole=True)
    d.say("flags", "get_checks", task_id="op")
    d.say("moves", "available_actions", task_id="op.pg_n7")
    d.say("graph", "get_graph", root_id="op")
    d.say("projects", "list_projects")
    d.say("agents", "list_agents")
    d.say("usage", "usage")
    d.say("text", "canon", section="2.7")
    T.tech_report(e, "the door said a move it refuses", "op.pg_n7", ME)
    d.say("reports", "tech_reports")
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(TL, "llm_factory", lambda *a, **k: Checker({"c3", "c3_p"}))
        d.say("work", "review_decomposition", task_id="op.pg_n3", draft=True)
    T.signal(e, "op.pg_n2", "BLOCK", ME, reason="its producer is not there", blocker_task_ids=["op.pg_n3"])
    d.say("block", "get_task", task_id="op.pg_n2", section="block")
    T.signal(e, "op.pg_n7", "CHALLENGE", ME, reason="its criteria contradict each other")
    d.say("challenge", "get_task", task_id="op.pg_n7", section="challenge")
    # …and every field of every form, each by a case that says it
    d.say("history_refused", "get_task", task_id="op.pg_n7", section="history")
    d.say("entry_refused", "get_task", task_id="op.pg_n7", section="history/1")
    d.say("register_split", "get_task", task_id="op", section="register")
    d.say("probes", "probe_inputs", task_id="op.pg_n5")
    d.say("withheld", "available_actions", task_id="op.pg_n5")
    d.say("who", "act_as")
    d.say("usage_detail", "usage", detail=True)
    d.say("filed", "tech_report", text="the frontier named a move the door refused")
    T.resolve_report(e, "tr-1", "fixed", ME)
    d.say("reports_resolved", "tech_reports")
    repo = Path(os.environ["GFSO_DATA_DIR"]) / "repo"
    repo.mkdir()
    for git in (["init", "-q"], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "start"]):
        subprocess.run(["git", *git], cwd=repo, check=True)
    d.say("registered", "register_agent", agent_id="doc-exec", kind="llm-executor", workdir=str(repo))
    d.say("agents_listed", "list_agents")
    T.TOOLS["edit_scope"](e, "op.pg_n1", ["what the page draws first"])
    d.say("spec_scope", "get_task", task_id="op.pg_n1", section="spec")
    moved = criterion("reads_first", "only what is drawn is read")
    moved["check"] = [{**moved["check"][0], "command": "check reads_first --drawn"}]
    T.TOOLS["edit_criteria"](e, "op.pg_n5", [criterion("fast_live"), moved, criterion("drawn_first")])
    T.TOOLS["edit_accepted_risks"](e, "op.pg_n5", [*RISKS[:1], {**RISKS[0], "item": "a slow disk"}])
    T.TOOLS["edit_scope"](e, "op.pg_n5", ["what the page draws first"])
    d.say("drift_moved", "claim_drift", task_id="op.pg_n5")
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(TL, "llm_factory", lambda *a, **k: Checker({"c3", "c3_p", "c3_q"}))
        d.say("held_changed", "decompose", parent_id="op.pg_n3", accepted_risks=RISKS, children=[
            *_held(3)["children"], {"task_id": "op.pg_n3.q", "assignee": ME, "covers": ["c3"],
                                    "spec": {"description": "a part", "accepted_risks": RISKS,
                                             "criteria": [criterion("c3_q")]}}])
    _plan_cases(d)
    _cancel_case(d)
    TL.set_mode(e, l2_gate=False, agent=ME)
    T.TOOLS["edit_criteria"](e, "op", [criterion("g"), criterion("g_all_drawn")])
    d.say("work_parts", "decompose", parent_id="op.pg_n6", accepted_risks=RISKS, children=[
        {"task_id": "op.pg_n6.p", "assignee": ME, "covers": ["c6"],
         "spec": {"description": "a part", "accepted_risks": RISKS, "criteria": [criterion("c6_p")]}}])
    d.say("flags_unmet", "get_checks", task_id="op")
    d.say("holes_unmet", "list_holes")
    e.stops.pause("system", HELD_AT_START, hold=True)
    d.say("frontier_until_start", "next_steps", root_id="op")
    TL.stop_project(e, by=ME)
    d.say("frontier_stopped", "next_steps", root_id="op")
    e.stop()          # …a stopped engine takes no move: its outcome is not recorded
    d.say("not_recorded", "signal", idle=False, task_id="op.pg_n7", signal="CANCEL")
    return d


def _cancel_case(d: DocGraph) -> None:
    """A part cancelled whose criterion no other part covers, in a project of its own: each part of the document's `op`
    covers `g`."""
    e = d.reg.engine("cancel")
    TL.set_mode(e, l2_gate=False, agent=ME)
    T.create_task(e, "op", {"description": "the goal", "accepted_risks": RISKS,
                            "criteria": [criterion("g"), criterion("h")]}, ME)
    T.decompose(e, "op", [{**_doc_part(i), "covers": [c]} for i, c in ((1, "g"), (2, "h"))], accepted_risks=RISKS)
    d.say("uncovers", "signal", project="cancel", task_id="op.pg_n1", signal="CANCEL")


def _plan_cases(d: DocGraph) -> None:
    """A plan of its own project, said while it is written — the frontier naming it — and once written."""
    go = threading.Event()

    def authored(e, request, root_id, **_):
        go.wait(60)
        return SimpleNamespace(root_id=build_graph_live(_plan(), request, e, root_id=root_id, assignee=agent_id())[1])
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(TL, "_PLANNING", {})
        mp.setattr(planning._decompose, "default_llm", planner)
        mp.setattr(planning._decompose, "decompose_into", authored)
        mp.setattr(planning._decompose, "refine_with", lambda *a, **k: (False, None, []))
        mp.setattr(planning, "_review", lambda *a, **k: {"by": "m"})
        d.reg.engine("plan")
        handle = HANDLE.search(_door_said(d.reg, "plan", {"request": GOAL, "project": "plan"}))[0]
        d.say("writing", "plan", project="plan", writing=handle)
        d.say("frontier_plans", "next_steps", project="plan")
        go.set()
        while "\nwriting · " in "\n" + _door_said(d.reg, "plan", {"writing": handle, "project": "plan"}):
            time.sleep(0.05)
        d.say("plan", "plan", project="plan", writing=handle)
    _cut_case(d)


def _cut_case(d: DocGraph) -> None:
    """A note's round that took a check out of the goal, his words twice read as not asking it — and the plan past what one
    answer holds."""
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(TL, "_PLANNING", {})
        mp.setattr(TL, "PLAN_TEXT_MAX", 0)
        mp.setattr(planning._decompose, "default_llm", lambda *a, **k: round_)
        mp.setattr(planning, "_review", lambda *a, **k: {"by": "m"})
        round_ = Model([fold(COUNTS)], cut=turns(False, False))
        asked = {"plan": A.render(GOAL, plan_of(STRICT), {"by": "m"}), "note": "see to it", "project": "plan"}
        while "\nwriting · " in "\n" + d.say("plan_cut", "refine_plan", **asked):
            time.sleep(0.05)


@pytest.fixture(scope="module")
def doc_graph(tmp_path_factory):
    mp = pytest.MonkeyPatch()
    mp.setenv("GFSO_L2_GATE", "1")
    mp.setenv("GFSO_DATA_DIR", str(tmp_path_factory.mktemp("doc")))
    mp.setattr(S, "_principal_of", S._principal_of)
    reg = ProjectRegistry(default_storage="memory", default_llm="stub", seed=False)
    d = _doc_graph(reg)
    yield d
    for e in list(reg._engines.values()):
        e.stop()
    mp.undo()
