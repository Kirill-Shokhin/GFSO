"""A repair patch is read by the admission when it is taken: E2 T03's last round wrote a probe naming an unpinned file while
answering other findings, nothing re-read it, and the build's refusal ended a paid authoring (2026-11-02). Through the real
build: a stubbed one hid that a rewrite under a new name still ended the authoring (critic, same day)."""
import copy
import json

import pytest

import gfso.decompose as D
from gfso.critic import runner
from gfso.critic.types import NodeCritique
from gfso.decompose import artifact, planning
from tests.support import make_engine
from tests.test_a_note_s_requirements_reach_the_criteria import _Says
from tests.test_the_go_only_adds_to_the_plan import GOAL, _plan as _goal_plan


def _ok(name, cmd="./prog --check"):
    return {"name": name, "description": name, "check": [{"behaviour": "b", "command": cmd, "expect": "0"}]}


def _bad(name):
    return {"name": name, "description": name, "check": [{"behaviour": "b", "command": "cat {inputs}/transcript.md", "expect": "x"}]}


_RISK = [{"factor": "f", "estimate": {"P": 0.1, "impact": "low"}, "justification": "j", "invalidation_condition": "c"}]


def _plan():
    return {"name": "g", "root_criteria": [_ok("r", "./prog --r")], "accepted_risks": _RISK, "deps": [],
            "subtasks": [{"id": "a", "name": "a", "writes": ["a.c"], "criteria": [_ok("design", "./prog --a")]},
                         {"id": "b", "name": "b", "writes": ["b.c"], "criteria": [{"name": "open", "description": "o", "check": []}]}],
            "mappings": [{"criterion": "r", "child_id": "a"}, {"criterion": "r", "child_id": "b"}]}


_FIXED_B = {"id": "b", "name": "b", "writes": ["b.c"], "criteria": [_ok("open", "./prog --b")]}


def _authored(monkeypatch, *rounds):
    patches = iter(rounds)
    monkeypatch.setattr(D, "audit_fix", lambda *a, **k: next(patches, {}))
    e = make_engine()
    e.start()
    try:
        _, spec, _problems = D._build_verified(_plan(), "req", e, "root", "user", llm=None)
    finally:
        e.stop()
    return spec, {k["id"]: k for k in spec["subtasks"]}


@pytest.mark.parametrize("a_after,kept", [
    ([_bad("design")], ["design"]),                         # rewritten under its own name
    ([_bad("renamed")], ["design"]),                        # …under another, the part's only criterion
    ([_ok("second", "./prog --s"), _bad("renamed")], ["second", "design"]),  # …beside a sound one: the sound one stands, nothing ties the refused to the old
])
def test_the_last_round_s_patch_cannot_end_the_authoring_at_its_build(monkeypatch, a_after, kept):
    spec, kids = _authored(monkeypatch, {}, {"subtasks": [{**kids_a(), "criteria": a_after}, _FIXED_B]})
    assert not D._refused_probes(spec), "the build got nothing the admission refuses"
    assert [c["name"] for c in kids["a"]["criteria"]] == kept
    assert kids["b"]["criteria"] == [_ok("open", "./prog --b")], "another node's sound patch stands"


def kids_a():
    return {"id": "a", "name": "a", "writes": ["a.c"]}


def test_a_refused_new_criterion_does_not_take_the_fix_beside_it_back(monkeypatch):
    spec, kids = _authored(monkeypatch, {}, {"subtasks": [kids_a() | {"criteria": [_ok("design", "./prog --a")]},
                                                          {**_FIXED_B, "criteria": [_ok("open", "./prog --b"), _bad("beside")]}]})
    assert not D._refused_probes(spec)
    assert [c["name"] for c in kids["b"]["criteria"]] == ["open"] and kids["b"]["criteria"][0]["check"]


def test_a_patch_a_later_round_can_still_finish_is_left_to_it(monkeypatch):
    """Round 1 breaks `design`, round 2 is told and pins it: taken back on the spot, it was never told (critic)."""
    told = []
    patches = iter([{"subtasks": [kids_a() | {"criteria": [_bad("design")]}, _FIXED_B]},
                    {"subtasks": [kids_a() | {"criteria": [_ok("design", "./prog --new")]}]}])
    monkeypatch.setattr(D, "audit_fix", lambda llm, req, sp, problems, ex, **_: told.append(problems) or next(patches, {}))
    e = make_engine()
    e.start()
    try:
        _, spec, _p = D._build_verified(_plan(), "req", e, "root", "user", llm=None)
    finally:
        e.stop()
    assert any("design" in str(x) for x in told[1]), "the second round is told"
    assert {k["id"]: k for k in spec["subtasks"]}["a"]["criteria"][0]["check"][0]["command"] == "./prog --new"


def test_what_no_round_could_pin_leaves_and_the_authoring_goes_on(monkeypatch):
    """Refused from the start and never repaired: no admitted text to go back to, so it leaves, its part with it, said."""
    spec, kids = _authored(monkeypatch, {}, {})
    assert "b" not in kids and "a" in kids and not D._refused_probes(spec)
    assert not [m for m in spec["mappings"] if m["child_id"] == "b"]


def test_a_root_criterion_refused_leaves_with_its_mappings():
    plan = _plan()
    bad = {**plan, "root_criteria": [_ok("r", "./prog --r"), _bad("r2")], "mappings": plan["mappings"] + [{"criterion": "r2", "child_id": "a"}]}
    out = D._taken_back([plan], bad, None)
    assert [c["name"] for c in out["root_criteria"]] == ["r"]
    assert not [m for m in out["mappings"] if m["criterion"] == "r2"]


def test_what_is_taken_back_is_said_where_the_customer_reads():
    """Stranger run s17b: the core criterion never admitted left the plan, said only on the progress line, and the
    client gave the go without hearing a requirement was gone. It reaches the plan FILE, which the customer reads whole
    (a critic: carried in the build's holes it never reached the file, and the sufficiency round overwrote it).
    CONTROL: drop `"taken_back": self.said` in `planning._TakenBack.into` and it is red."""
    plan, back = _plan(), planning._TakenBack(None)
    D._taken_back([plan], {**plan, "root_criteria": [_ok("r", "./prog --r"), _bad("r2")]}, back)
    text = artifact.render("the goal", plan, back.into({"by": "m"}))
    assert "taken_back" in text and "r2 leaves: no version of it was admitted" in text, text[-600:]


_CORE = "the tool lists every file extension under the given directory with its count, sorted by count " * 3


def test_the_line_says_what_left_and_the_part_that_went_with_it():
    """The customer read «root / core leaves: no version of it was admitted» — a name, not what it required — and not
    that the part it was the only criterion of left too. CONTROL: drop `— it required: …` from the line in `_taken_back`
    (or the part's line) and it is red."""
    plan = _plan()
    bad = {**plan, "root_criteria": [_ok("r", "./prog --r"), {**_bad("core"), "description": _CORE}],
           "subtasks": [plan["subtasks"][0], {**plan["subtasks"][1], "criteria": [{**_bad("open"), "description": "o"}]}]}
    back = planning._TakenBack(None)
    out = D._taken_back([plan], bad, back)
    said = back.into({})["taken_back"]
    core = next(x for x in said if "core leaves" in x)
    assert _CORE[:100] in core and len(core) < 300, core
    assert "b" not in {k["id"] for k in out["subtasks"]}
    assert any(x.startswith("b ") and "part" in x and "leaves" in x for x in said), said


def test_a_criterion_a_later_round_re_admits_is_not_said_to_have_left():
    """`_TakenBack` accumulates over the authoring's rounds; a later round that writes the criterion again, admitted,
    leaves it in the plan, and the file must not tell the customer it is gone. CONTROL: return every line in `into`."""
    back = planning._TakenBack(None)
    back("repair: the rounds are spent, what the admission refuses is taken back: root / core leaves: no version of it "
         "was admitted — it required: x | a / design leaves: no version of it was admitted — it required: y")
    a, b = _plan()["subtasks"]
    final = {**_plan(), "root_criteria": [_ok("r", "./prog --r"), _ok("core", "./prog --core")],
             "subtasks": [{**a, "criteria": [_ok("other")]}, b]}
    assert back.into({}, final)["taken_back"] == ["a / design leaves: no version of it was admitted — it required: y"]
    assert "taken_back" not in back.into({}, {**final, "subtasks": [{**a, "criteria": [_ok("design")]}, b]})


def test_what_the_round_on_the_customers_note_takes_back_reaches_the_file(monkeypatch):
    """`refine` passed the raw progress to the round that folds in the note: what that round took back never reached the
    file. CONTROL: pass `progress` instead of `back` to `refine_with` in `planning.refine` and it is red."""
    said = "repair: the rounds are spent, what the admission refuses is taken back: root / gone leaves: no version"
    monkeypatch.setattr(D, "default_llm", lambda *a, **k: _Says(json.dumps({"gaps": []})))
    monkeypatch.setattr(D, "repaired_before_build", lambda spec, *a, **k: spec)
    monkeypatch.setattr(D, "refine_with", lambda *a, progress=None, **k: (progress(said), (False, None, []))[1])
    monkeypatch.setattr(planning, "extract_spec", lambda *a, **k: copy.deepcopy(_goal_plan()))
    monkeypatch.setattr(runner, "review_decomposition", lambda e, rid, llm=None: NodeCritique(str(rid), gate_passed=True))
    out = artifact.parse(planning.refine(artifact.render(GOAL, _goal_plan()), "a note", "m", progress=lambda m: None))
    assert any("gone leaves" in x for x in out["review"].get("taken_back") or ()), out["review"]


def test_a_new_part_keeps_what_is_admitted_of_it():
    plan = _plan()
    bad = {**plan, "subtasks": plan["subtasks"] + [{"id": "c", "criteria": [_ok("k", "./prog --c"), _bad("x")]}]}
    out = D._taken_back([plan], bad, None)
    assert [c["name"] for c in next(k for k in out["subtasks"] if k["id"] == "c")["criteria"]] == ["k"]


def test_a_part_the_patch_adds_with_nothing_admitted_leaves_with_its_seams(monkeypatch):
    spec, kids = _authored(monkeypatch, {}, {"subtasks": [_FIXED_B, {"id": "c", "name": "c", "writes": ["c.c"], "criteria": [_bad("x")]}],
                                             "mappings": _plan()["mappings"] + [{"criterion": "r", "child_id": "c"}],
                                             "deps": [{"from": "a", "to": "c", "why": "w", "reads": ["a.c"]}]})
    assert "c" not in kids and not D._refused_probes(spec)
    assert not [m for m in spec["mappings"] if m["child_id"] == "c"] and not spec["deps"]


def test_a_contract_held_as_issued_is_not_touched():
    plan = {**_plan(), "root_criteria": [_bad("held")]}
    assert D._taken_back([plan], plan, None, contract_fixed=True)["root_criteria"] == plan["root_criteria"]
