"""The agents' door answers only what has meaning, a move by its outcome, and a read as its page discloses it.

The person (12-09): «чтение ноды - 150 символов. сигнал -10 символов. о каких тысячах у тебя речь?»; «твой принят это 25
символов … критерии … сразу не вываливаются. они раскрываются … раскрыть еще один пункт это ввести команду на 30
символов а вывалить ненужное - это засрать контекст»; «поэтапное раскрытие решает задачу как показать 50 символов
вместо 500 а не вместо 50к»; «команды работают не по принят отказан а по типу объекта». Measured on the development
graph that day: the engineering frontier's first read 47,604 characters — 25,920 of them the taken nodes' statements, 6,276
a held act's lift written out per line, 1,832 a legend of templates —; an accepted ACCEPT 946, its `next` about another
node; a refused ACCEPT 6,385 of unmet checks of other nodes; `get_task` of a leaf of three criteria 4,539, of a split of
79 criteria 87,761. The regulation of every answer is `docs/door_answers.md`; this file pins the node's three criteria
that are about meaning: an_answer_holds_only_what_has_meaning, a_move_answers_its_outcome, a_read_discloses_like_the_page.

The fixture has the development graph's scale: a root split into 120 parts of long ids, each part twelve criteria of
paragraph length and a description quoting the person; 19 parts taken, 25 more taken with a split of theirs held for its
review, one delivered and failed by its validator, one challenged, fifty waiting on producers not passed, the rest
offered."""
from __future__ import annotations

import json
import re

import anyio
import pytest
from mcp.shared.memory import create_connected_server_and_client_session

import gfso.mcp.server as S
from gfso import tools as T, tools_llm as TL
from gfso.config import Principal
from gfso.engine.validation import DraftUnreviewed
from gfso.mcp import text as X
from gfso.mcp.server import create_server
from tests.support import words_read, DENIAL_ENTRY, criterion, make_engine

ME = "user"
WORDS = "the run of the base case passes on two consecutive runs on one build, per platform " * 3
RISKS = [{"item": "fixture", "predictability": "extraordinary", "justification": "a", "invalidation_condition": "n",
          "p": 0.01, "impact": "the run stops and is resumed"}, DENIAL_ENTRY]
PARTS, TAKEN, HELD, WAITING = 120, 19, 25, 50
#: a part's id as long as the development graph's are (`dir_operational.op_the_whole_page_in_hundreds_of_ms.pg_n2`)
PART = "root.d{}_the_page_reads_only_what_it_draws_first".format
#: what the person asked of a part, quoted in its statement
ASKED = "«чтение ноды - 150 символов»"
FAILED, CHALLENGED = PART(TAKEN + HELD), PART(TAKEN + HELD + 1)
F = TAKEN + HELD


#: what the review of one held split says of the criterion it finds no part pinning
NOT_PINNED = "no part of the split pins what it names"
#: the held split whose review leaves a finding open
FOUND = TAKEN + 2


class Checker:
    """A Level-2 reader answering on every criterion it is asked about: `insufficient` on those it `fails`."""
    _model, stage_hint, on_tick = "fake", "", None

    def __init__(self, about, fails=()):
        self.about, self.calls, self.fails = about, [], set(fails)

    def complete(self, prompt, context=None, **kw):
        self.calls.append({"cost_usd": 0.0})
        names = sorted(n for n in self.about if n in prompt)
        return json.dumps({"criteria": [{"criterion": n, "verdict": "insufficient" if n in self.fails else "sufficient",
                                         "why": NOT_PINNED if n in self.fails else "read"} for n in names],
                           "conflicts": [], "gaps": [], "obligations": [], "decided": [], **words_read(prompt)})

    def __getattr__(self, name):
        return lambda *a, **k: None


def _part(i: int) -> dict:
    """Part i; one of the last `WAITING` consumes one of the twenty before them, as the dev graph's waits on producers."""
    on = [{"from": PART(PARTS - WAITING - 20 + i % 20), "glue": "reads it"}] if i >= PARTS - WAITING else []
    return {"task_id": PART(i), "assignee": ME, "covers": ["g"], "deps": on,
            "spec": {"name": f"Part {i}: the page reads only what it draws first",
                     "description": f"His request {i}: {ASKED}\n" + WORDS * 3, "accepted_risks": RISKS,
                     "criteria": [criterion(f"c{i}_{j}", WORDS, asked=ASKED) for j in range(12)]}}


def _child(i: int) -> dict:
    return {"task_id": f"{PART(i)}.p", "assignee": ME, "covers": [f"c{i}_{j}" for j in range(12)],
            "spec": {"description": "a part", "accepted_risks": RISKS, "criteria": [criterion("p")]}}


def _held_split(e, i: int) -> None:
    with pytest.raises(DraftUnreviewed):
        T.decompose(e, PART(i), [_child(i)], accepted_risks=RISKS)


def build(tmp_path_factory):
    """The graph, its engine started; the caller stops it."""
    mp = pytest.MonkeyPatch()
    mp.setenv("GFSO_L2_GATE", "1")
    mp.setenv("GFSO_DATA_DIR", str(tmp_path_factory.mktemp("data")))
    mp.setattr(S, "_principal_of", lambda ctx: Principal(ME, (ME,), "test", "test"))
    mp.setattr(TL, "llm_factory", lambda *a, **k: Checker({"g", "p"}))
    e = make_engine(llm=None, check_interval=10_000, state_timeout=0)
    e.start()
    root = lambda: (T.create_task(e, "root", {"description": "the goal", "accepted_risks": RISKS,
                                              "criteria": [criterion("g")]}, ME), e.wait_idle())
    root()
    TL.review_decomposition(e, "root", draft=True)
    root()
    T.signal(e, "root", "ACCEPT", ME)
    e.wait_idle()
    parts = [_part(i) for i in range(PARTS)]
    with pytest.raises(DraftUnreviewed):
        T.decompose(e, "root", parts, accepted_risks=RISKS)
    TL.review_decomposition(e, "root", draft=True)
    T.decompose(e, "root", parts, accepted_risks=RISKS)
    e.wait_idle()
    for i in range(TAKEN + HELD + 2):
        T.signal(e, PART(i), "ACCEPT", ME)
    e.wait_idle()
    for i in range(TAKEN, TAKEN + HELD):
        _held_split(e, i)
    T.signal(e, FAILED, "DELIVER", ME, result="built it", self_validation="PASS")
    e.wait_idle()
    e.record_exec_verdict(FAILED, "FAIL", [f"c{F}_0"], "instrument", per_criterion=[
        {"criterion": f"c{F}_{j}", "verdict": "pass" if j else "fail", "behaviours": [f"c{F}_{j} holds"],
         "evidence": f"ran `check c{F}_{j}`: " + ("exit 0" if j else "exit 1, 41 fetched, 3 expected")}
        for j in range(12)])
    T.signal(e, CHALLENGED, "CHALLENGE", ME, reason="its criteria contradict each other")
    e.wait_idle()
    return e, mp


#: the moves made at the door over the fixture, each by what it is about: made while the fixture's engine runs (the
#: suite stops an engine at the end of the test that started it, and every read below runs on the graph as it stands)
MOVES = {"other": ("signal", {"task_id": PART(TAKEN + HELD + 2), "signal": "ACCEPT"}),
         "plain": ("signal", {"task_id": PART(TAKEN + HELD + 3), "signal": "ACCEPT"}),
         "undone": ("signal", {"task_id": PART(70), "signal": "ACCEPT"}),
         "by_state": ("signal", {"task_id": PART(PARTS - 1), "signal": "DELIVER", "result": "r"}),
         "pass_offered": ("signal", {"task_id": PART(PARTS - 2), "signal": "PASS"}),
         "held": ("decompose", {"parent_id": PART(TAKEN), "children": [_child(TAKEN)], "accepted_risks": RISKS})}


def dev_graph(tmp_path_factory):
    """The graph built, one held split's review leaving a finding open; its engine running."""
    e, mp = build(tmp_path_factory)
    with pytest.MonkeyPatch.context() as found:
        found.setattr(TL, "llm_factory", lambda *a, **k: Checker({f"c{FOUND}_{j}" for j in range(12)} | {"p"},
                                                                 {f"c{FOUND}_0"}))
        TL.review_decomposition(e, PART(FOUND), draft=True)
    return e, mp


@pytest.fixture(scope="module")
def dev(tmp_path_factory):
    e, mp = dev_graph(tmp_path_factory)
    e.moved = dict(zip(MOVES, reads(e, *MOVES.values())))
    yield e
    e.stop()
    mp.undo()


def reads(e, *calls) -> list[str]:
    """Each (verb, arguments) answered at the agents' door, in one session."""
    async def go():
        async with create_connected_server_and_client_session(create_server(e)._mcp_server) as c:
            return ["".join(x.text for x in (await c.call_tool(verb, args)).content) for verb, args in calls]
    return anyio.run(go)


def read(e, verb, **args) -> str:
    return reads(e, (verb, args))[0]


def _mine(e) -> list[dict]:
    """The actionable steps of the reader's, as the frontier's record holds them."""
    return [s for s in TL.next_steps(e)["steps"] if s.get("mine") and not T.is_offer(s)]


def test_the_frontier_answers_each_actionable_node_by_its_id_and_move_within_4000(dev):
    said = read(dev, "next_steps")
    assert len(said) < 4000, (len(said), said[:3000])
    for s in _mine(dev):         # …by the node its call is made on: a taken whole's, its part's ACCEPT
        on = X.on(s)
        line = next((ln for ln in said.splitlines() if (on.removeprefix("root.") if on != "root" else ".") in ln), "")
        assert line, (s["task_id"], said)
    assert "DELIVER" in said and "held" in said and "FAIL 1:" in said, said


def test_the_frontier_holds_no_statement_legend_or_directive_its_call_did_not_name(dev):
    said = read(dev, "next_steps")
    assert WORDS[:40] not in said and ASKED not in said, "a taken node's statement was said"
    assert "says:" not in said and "one call away" not in said, "a legend of templates was said"
    advances = [ln.split("advance: ")[1] for ln in said.splitlines() if "advance: " in ln]
    assert len(advances) == len(set(advances)), f"a held act's advance said more than once: {advances}"


def test_a_move_says_nothing_of_another_node(dev):
    said = dev.moved["other"]
    assert said.startswith("accepted"), said
    others = {m for m in re.findall(r"root\.d\d+_\w+", said)} - {PART(TAKEN + HELD + 2)}
    assert not others and "next" not in said, said


def test_an_accepted_move_answers_its_outcome_and_state_within_40(dev):
    said = dev.moved["plain"]
    assert said == "accepted · EXECUTING" and len(said) <= 40, said


def test_an_accepted_move_that_left_something_undone_says_it_in_45_more(dev):
    """A consumer taken while its producer has not passed: taken, and it cannot start."""
    bare, _, rest = dev.moved["undone"].partition("\n")
    assert bare == "accepted · EXECUTING" and rest.startswith("cannot start: waits on"), dev.moved["undone"]
    assert len(rest) <= 45 + len(PART(50)), (len(rest), rest)


def test_a_refused_move_answers_what_refuses_it_and_the_move_that_lifts_it_within_400(dev):
    for k in ("by_state", "pass_offered"):
        said = dev.moved[k]
        assert said.startswith("refused · ") and "ACCEPT" in said and len(said) <= 400, (k, len(said), said)


def test_a_held_act_says_its_state_and_its_advance_once(dev):
    said = dev.moved["held"]
    first, _, changed = said.partition("\n")
    assert first.startswith("held · ") and said.count("review_decomposition") == 1, said
    assert len(first) <= 250 and changed.startswith("Made over ") and "it now holds" in changed, (len(first), said)


def test_a_node_read_answers_what_the_page_shows_before_any_click(dev):
    said = read(dev, "get_task", task_id=FAILED)
    assert said.startswith(f"Part {F}: the page reads only what it draws first · VALIDATING · held by {ME}"), said
    assert f"criteria 0/12: c{F}_0 ✗ · c{F}_1 ⊥" in said, said
    assert WORDS[:40] not in said and ASKED not in said and f"check c{F}_0" not in said, said
    assert len(said) <= 300 + 30 * 12, (len(said), said)


def test_each_part_the_page_opens_on_a_click_is_its_own_call(dev):
    c0, c1 = f"c{F}_0", f"c{F}_1"
    spec, crit, checks, history, verdict, criteria = reads(
        dev, ("get_task", {"task_id": FAILED, "section": "spec"}),
        ("get_task", {"task_id": FAILED, "section": f"criteria/{c0}"}),
        ("get_task", {"task_id": FAILED, "section": f"criteria/{c0}/checks"}),
        ("get_task", {"task_id": FAILED, "section": "history"}),
        ("get_verdict", {"task_id": FAILED, "criterion": c0}),
        ("get_task", {"task_id": FAILED, "section": "criteria"}))
    assert f"His request {F}" in spec and c1 not in spec, spec
    assert WORDS[:40] in crit and ASKED in crit and c1 not in crit and len(crit) < 800, crit
    assert f"check {c0}" in checks and c1 not in checks and len(checks) < 300, checks
    assert "ACCEPT" in history and "DELIVER" in history and len(history) < 600, history
    assert "41 fetched, 3 expected" in verdict and c1 not in verdict and len(verdict) < 1500, verdict
    assert all(f"c{F}_{j}" in criteria for j in range(12)) and f"check c{F}_11" in criteria, criteria


def test_a_review_answers_its_count_and_its_findings_by_their_own_call(dev):
    review, findings = reads(dev, ("get_review", {"task_id": PART(TAKEN + 1)}),
                             ("get_review", {"task_id": PART(TAKEN + 1), "section": "findings"}))
    assert review.startswith("review") and "held" in review and len(review) <= 300, review
    assert "review_decomposition" not in findings or len(findings) <= 300, findings


def test_a_cancel_says_the_criteria_it_uncovers_and_the_move_that_covers_them(monkeypatch):
    """The coverage a cancelled child took with it, by criterion, and its lift — not the keys of its record. Over a split
    of its own: every part of the graph above covers `g`, so none cancelled uncovers it."""
    monkeypatch.setenv("GFSO_L2_GATE", "0")
    monkeypatch.setattr(S, "_principal_of", lambda ctx: Principal(ME, (ME,), "test", "test"))
    e = make_engine(llm=None, check_interval=10_000, state_timeout=0)
    e.start()
    T.create_task(e, "root", {"description": "the goal", "accepted_risks": RISKS,
                              "criteria": [criterion("g"), criterion("h")]}, ME)
    T.decompose(e, "root", [{"task_id": k, "assignee": ME, "covers": [c],
                             "spec": {"description": k, "accepted_risks": RISKS, "criteria": [criterion("p")]}}
                            for k, c in (("one", "g"), ("other", "h"))], accepted_risks=RISKS)
    e.wait_idle()
    said = read(e, "signal", task_id="one", signal="CANCEL")
    assert "uncovers: root/g · lift: map_criterion(parent_id=root" in said, said
    assert "criteria_it_carried" not in said and "parent_id," not in said, said


def test_a_standing_challenge_is_read_with_its_reason_and_who_answers_it(dev):
    said = read(dev, "get_task", task_id=CHALLENGED, section="challenge")
    assert "its criteria contradict each other" in said and f"answered by {ME}" in said, said
    assert "ACCEPT_CHALLENGE" in said and "REJECT_CHALLENGE" in said, said


def test_a_verdict_never_delivered_names_no_lift(dev):
    """⊥ on a node never delivered: nothing but its work lifts it — no validator run is offered."""
    said = read(dev, "get_verdict", task_id=PART(51))
    assert said.startswith("⊥ · not validated") and "lift" not in said, said


def test_a_held_acts_open_findings_are_read_with_their_reasons(dev):
    """`awaits answers to N` is answerable from one read: each open finding by its key and what the review said."""
    review, found = reads(dev, ("get_review", {"task_id": PART(FOUND)}),
                          ("get_review", {"task_id": PART(FOUND), "section": "findings"}))
    assert "awaits answers to 1" in review, review
    assert f"c{FOUND}_0" in found and NOT_PINNED in found, found


def test_entering_names_the_first_move_as_the_call_that_makes_it(dev):
    """The first move of the reader's, said where he enters, as a call with its arguments — a held act's review with
    `draft=true` (`tools.next_for`, the one place it is said)."""
    said = T.next_for(dev, ME, entering=True)["next"]
    assert said.startswith("review_decomposition(task_id=root.d") and said.endswith("draft=true)"), said

