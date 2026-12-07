"""A move's answer at the agents' door carries its own outcome and what it changed — what an act made over a held one
dropped, changed and added, said item by item where it fits, past that counted and read by itself; the draft it composed, a review's open findings and another party's next move are named by
their size and the read that answers them, never the move made again, where the name is shorter than the part. The
caller's own next move is said, a list it carries counted. And no answer at this door is longer than its bound, whatever
the verb: `get_review` and `review_decomposition` are read by their digest — the review's outcome, each open finding by
its key and what the review said of it, each answer with its reason said once for every key it answers, a held act's
lift and the draft it composed, the rest counted; past the bound the answers keyed, then counted, then the reasons that
do not fit read by their sections —, any other answer past it says what fits of each part and names the rest by the read
of its section; `whole=true` lists a record's sections, `section=<path>` answers one, paged past the bound as it is
said, a step `#<n>` the entry at that place. The HTTP door's JSON is shaped by none of this; it gains four fields the
reads named need: `get_review`'s `draft_review.composed` and `draft_review.changed`, a dispute's `draft`, a signal's
`next_on`.

The author (12-05): «каждый запрос в систему отдает результат без мусора и только о том, о чем спросили». Measured
2026-12-07: a held `decompose` answered ~76 KB, its composed split said three times (`error`, `reason`, `composed`), every
mapping listed; each `dispute_finding` listed every finding still open; an ACCEPT carried the frontier's paragraph on
another node's held review; on the development graph `get_review` answered 316-321 KB at this door,
`review_decomposition` 100-253 KB. Over the first digest (critic, 12-07): an act over a held one answered `<1, listed
by …>` for a one-item change, pointing at the whole draft; `dir_operational`'s review read as a check 18.9 KB, one
reason said 11 times; a section page 16-17.6 KB, its long keys said again as headings; a key `#1` hid the entry at
place 1.

Red on 862d692a. Mutation controls: `READ` emptied; the refusal's line carrying the whole composed draft; `added` left
out of what an act changed; the caller's own move named rather than said; the review read whole at this door; a part
named whatever its size; the bound lifted; a section read as the whole record; a finding's reason matched by the prefix
of its key; what an act changed counted whatever its size, or read by the whole draft; an answer's reason said per key,
and no step past the bound; a page measured by the record's size; a key matched before a place (each red on the first
digest, 8736a707)."""
from __future__ import annotations

import inspect
import json
import re

import anyio
import pytest
from mcp.shared.memory import create_connected_server_and_client_session

import gfso.mcp.server as S
from gfso import tools as T, tools_llm as TL
from gfso.config import Principal
from gfso.core.graph.review import draft_record_key, finding_keys
from gfso.core.types import TaskId
from gfso.engine.moves import READS
from gfso.engine.validation import DraftUnreviewed
from gfso.engine import frontier as F
from gfso.mcp import text as X
from gfso.mcp.digest import frontier_digest
from gfso.mcp.server import create_server
from tests.support import DENIAL_ENTRY, criterion, make_engine

ME = "user"
N = 12
G = [f"g{i}_holds_over_the_whole_output" for i in range(N)]
#: a held act's own review, where the review and the dispute read the node as it stands unless asked for the draft
ON_DRAFT = {"draft": True} if "draft" in inspect.signature(T.dispute_finding).parameters else {}
#: the act held on a node, as its drafts name it
HELD = lambda drafts: getattr(drafts, "held", None) or drafts.pick
RISKS = [{"item": "fixture", "predictability": "extraordinary", "justification": "a", "invalidation_condition": "n",
          "p": 0.01, "impact": "the run stops and is resumed"}, DENIAL_ENTRY]


class Checker:
    """A Level-2 reader answering `verdict` on every criterion of the fixture's it is asked about."""
    _model, stage_hint, on_tick = "fake", "", None

    def __init__(self, verdict, about):
        self.verdict, self.about, self.calls = verdict, about, []

    def complete(self, prompt, context=None, **kw):
        self.calls.append({"cost_usd": 0.0})
        names = sorted(n for n in self.about if n in prompt)
        return json.dumps({"criteria": [{"criterion": n, "verdict": self.verdict, "why": "read"} for n in names],
                           "conflicts": [], "gaps": [], "obligations": [], "decided": []})

    def __getattr__(self, name):
        return lambda *a, **k: None


@pytest.fixture(autouse=True)
def _door(monkeypatch):
    monkeypatch.setenv("GFSO_L2_GATE", "1")
    monkeypatch.setattr(S, "_principal_of", lambda ctx: Principal(ME, (ME,), "test", "test"))


def _review(e, monkeypatch, verdict, node="root"):
    about = set(G) if node == "root" else {"c0"}
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: Checker(verdict, about))
    return TL.review_decomposition(e, node, **ON_DRAFT)


def _kids(n, under="root", covers=None):
    return [{"task_id": f"{under}.{i}" if under != "root" else f"k{i}", "assignee": ME,
             "covers": covers or G[i::n] or G[:1],
             "spec": {"description": f"part {i}", "accepted_risks": RISKS, "criteria": [criterion(f"c{i}")]}}
            for i in range(n)]


def _held(act):
    with pytest.raises(DraftUnreviewed):
        act()


@pytest.fixture
def engine(monkeypatch):
    """A root of N criteria, its goal reviewed, accepted by its holder."""
    e = make_engine(llm=None, check_interval=10_000, state_timeout=0)
    e.start()
    root = lambda: (T.create_task(e, "root", {"description": "the goal", "accepted_risks": RISKS,
                                              "criteria": [criterion(g) for g in G]}, ME), e.wait_idle())
    root()
    _review(e, monkeypatch, "sufficient")
    root()
    T.signal(e, "root", "ACCEPT", ME)
    e.wait_idle()
    yield e
    e.stop()


def _call(e, verb, args) -> str:
    async def go():
        async with create_connected_server_and_client_session(create_server(e)._mcp_server) as c:
            return "".join(x.text for x in (await c.call_tool(verb, args)).content)
    return anyio.run(go)


def test_a_held_decompose_says_its_refusal_once_what_it_added_and_names_the_draft_it_composed(engine):
    _held(lambda: T.decompose(engine, "root", _kids(N), accepted_risks=RISKS))
    said = _call(engine, "decompose", {"parent_id": "root", "children": _kids(N + 1), "accepted_risks": RISKS})
    assert "held: true" in said and "review_decomposition('root'" in said, said
    assert "by this one: children k12 added; mappings k12 added." in said, said
    assert f"{G[0]}→k0" not in said and "→k12" not in said, "the composed draft was said"
    assert said.count("a split's admission on root waits") == 1 and "lifts" not in said, said
    assert re.search(r"^composed: <\d+ chars> — get_review\(task_id=root, section=draft_review/composed\)$", said,
                     re.M), said
    assert len(said) < 1500, len(said)
    read = _call(engine, "get_review", {"task_id": "root", "section": "draft_review/composed"})
    assert f"{G[0]}→k0" in read and "children k12 added" in read, "the read named does not answer the draft"


def test_an_act_over_a_held_one_names_each_child_it_dropped_or_changed(engine):
    """What an act changed of the held one is its own outcome: said item by item, never counted where it fits."""
    _held(lambda: T.decompose(engine, "root", _kids(N), accepted_risks=RISKS))
    kids = _kids(1)
    kids[0]["spec"]["description"] = "part 0, said better"
    said = _call(engine, "decompose", {"parent_id": "root", "children": kids, "drops": ["k1"], "accepted_risks": RISKS})
    assert "children k1 dropped" in said and "children k0 contract description changed" in said, said
    assert "listed by" not in said, said


def test_an_act_over_a_held_one_says_what_the_draft_now_holds(engine):
    """What the draft now holds is the act's outcome too: an agent that sent two children over a held split of N learns
    the others still stand, at the door, without a second read (op_a_held_act_is_never_replaced_unsaid)."""
    _held(lambda: T.decompose(engine, "root", _kids(N), accepted_risks=RISKS))
    said = _call(engine, "decompose", {"parent_id": "root", "children": _kids(2), "accepted_risks": RISKS})
    assert f"it now holds children {', '.join(f'k{i}' for i in range(N))}; drops none" in said, said


def test_a_long_list_of_changes_is_counted_and_read_by_itself(engine, monkeypatch):
    """Past what fits, the changes are counted, and the read named answers them — not the whole draft."""
    monkeypatch.setattr(X, "OUTCOME", 40)
    _held(lambda: T.decompose(engine, "root", _kids(N), accepted_risks=RISKS))
    said = _call(engine, "decompose", {"parent_id": "root", "children": _kids(N + 2), "accepted_risks": RISKS})
    assert "by this one: <4, listed by get_review(task_id=root, section=draft_review/changed)>" in said, said
    read = _call(engine, "get_review", {"task_id": "root", "section": "draft_review/changed"})
    assert "children k13 added" in read and f"{G[0]}→k0" not in read, read
    review = _call(engine, "get_review", {"task_id": "root"})
    assert "changed: <4> — get_review(task_id=root, section=draft_review/changed)" in review, review


def test_a_dispute_says_what_it_disputed_and_names_the_drafts_list_left(engine, monkeypatch):
    _held(lambda: T.decompose(engine, "root", _kids(N), accepted_risks=RISKS))
    assert len(_review(engine, monkeypatch, "insufficient")["open_findings"]) == N
    again = _call(engine, "decompose", {"parent_id": "root", "children": _kids(N), "accepted_risks": RISKS})
    assert f"left open: <{N}, listed by get_review('root')>" in again and G[5] not in again, again
    said = _call(engine, "dispute_finding", {"task_id": "root", "criterion": G[0],
                                             "why": "the pinned check of c0 reads the very output g0 names", **ON_DRAFT})
    assert f"disputed: {G[0]}" in said, said
    assert G[5] not in said, "the open findings were listed"
    assert f"open_findings: <{N - 1} entries" in said and \
        "get_review(task_id=root, section=draft_review/open_findings)" in said, said
    for g in G[1:-2]:
        T.dispute_finding(engine, "root", g, "the pinned check of c0 reads the very output it names", **ON_DRAFT)
    last = _call(engine, "dispute_finding", {"task_id": "root", "criterion": G[-2],
                                             "why": "the pinned check of c0 reads the very output it names", **ON_DRAFT})
    assert f"open_findings: {G[-1]}" in last and "get_review" not in last, "a list shorter than its name was named"


def test_a_signal_says_the_callers_own_move_and_names_another_partys(engine, monkeypatch):
    four = _kids(4)
    four[3]["assignee"] = "bob"
    _held(lambda: T.decompose(engine, "root", four, accepted_risks=RISKS))
    _review(engine, monkeypatch, "sufficient")
    T.decompose(engine, "root", four, accepted_risks=RISKS)
    engine.wait_idle()
    T.signal(engine, "k0", "ACCEPT", ME)
    engine.wait_idle()
    _held(lambda: T.decompose(engine, "k0", _kids(3, "k0", ["c0"]), accepted_risks=RISKS))
    _review(engine, monkeypatch, "insufficient", "k0")
    mine = _call(engine, "signal", {"task_id": "k1", "signal": "ACCEPT"})
    assert "accepted: true" in mine and "next_on: k0" in mine, mine
    assert "IS HELD" in mine and "<1, listed by get_review('k0')>" in mine and "next_steps()" not in mine, mine
    monkeypatch.setattr(S, "_principal_of", lambda ctx: Principal("bob", ("bob",), "test", "test"))
    T.signal(engine, "k3", "ACCEPT", "bob")
    engine.wait_idle()
    theirs = _call(engine, "signal", {"task_id": "k3", "signal": "DELIVER", "result": "done", "self_validation": "PASS"})
    assert "next_is_mine: false" in theirs and re.search(r"^next: <\d+ chars> — next_steps\(\)$", theirs, re.M), theirs


#: what an answer at the agents' door is read within (the author's bound, 12-07) — a check, not a cut
LIMIT = 12_000
#: the verbs whose answer is a whole text its reader reads whole: a plan, by the room it declares
#: (`server.ANSWER_ROOM`), and the canon, the theory read where a question is about it
ROOMY = {"plan", "refine_plan", "canon"}
WORDS = "the run of the base case passes on two consecutive runs on one build, per platform " * 3


def _record(parts: int, open_keys: list, answers: int, reasons: int = 4) -> dict:
    """A review record of the development graph's size (`dir_canon_formal`, 2026-12-07): `parts` parts with their
    obligations, the first ~30 KB; the open ones with reasons of their real length (~650 chars); `answers` answers of
    ~900 chars each, `reasons` reasons among them (`dir_operational`: 30 answers, 15 reasons, one given 11 times); the
    read and its stamps."""
    return {"gate_passed": True, "semantic_covered": False, "model": "m", "ts": "t", "semantic_findings": WORDS * 20,
            "criteria_verdicts": [{"criterion": g, "verdict": "sufficient", "why": WORDS} for g in G],
            "undecided_obligations": [{"obligation": k[len("undecided: "):], "admits": f"admits {i}: (RE-CHECKED against the criteria as they stand now) {WORDS * 2}",
                                       "part": "k0"} for i, k in enumerate(open_keys)],
            "parts_obligations": [{"part": f"k{i}", "goal": WORDS, "criteria": {
                                      f"c{i}.{j}": [WORDS] * (10 if i == 0 else 1) for j in range(12 if i == 0 else 1)}}
                                  for i in range(parts)],
            "disputes": {f"undecided: [k1] {WORDS[:120]} answered {i}": {"why": f"a fact {i % reasons}: {WORDS * 3}",
                                                                          "by": ME,
                                                           "about": {"children": WORDS * 4}} for i in range(answers)},
            "read": {"node": "root", "context": {"goal": WORDS, "register": []}, "deps": [],
                     "criteria": {g: [WORDS, []] for g in G}, "covers": [[g, f"k{i}"] for i in range(parts) for g in G[:2]],
                     "children": {f"k{i}": {"goal": WORDS, "criteria": {f"c{i}": [WORDS * 3, []]}, "prefill": [],
                                            "deferral": None} for i in range(parts)}},
            "criteria_stamps": {g: [WORDS] * 4 for g in G}, "closed": [{"obligation": WORDS}] * 9}


def _dev_shaped(tmp_path_factory, held=True):
    """A graph shaped as the development graph's `dir_operational`: a root of 12 criteria split into 40 parts, a split
    over it held for its review — the node's review and the held act's, each with its findings, answers, read; or,
    not `held`, the node's review alone, 30 answers given among 4 reasons."""
    mp = pytest.MonkeyPatch()
    mp.setenv("GFSO_L2_GATE", "1")
    mp.setenv("GFSO_DATA_DIR", str(tmp_path_factory.mktemp("data")))
    mp.setattr(S, "_principal_of", lambda ctx: Principal(ME, (ME,), "test", "test"))
    e = make_engine(llm=None, check_interval=10_000, state_timeout=0)
    e.start()
    root = lambda: (T.create_task(e, "root", {"description": "the goal", "accepted_risks": RISKS,
                                              "criteria": [criterion(g) for g in G]}, ME), e.wait_idle())
    root()
    mp.setattr(TL, "llm_factory", lambda *a, **k: Checker("sufficient", set(G)))
    TL.review_decomposition(e, "root", **ON_DRAFT)
    root()
    T.signal(e, "root", "ACCEPT", ME)
    e.wait_idle()
    with pytest.raises(DraftUnreviewed):
        T.decompose(e, "root", _kids(40), accepted_risks=RISKS)
    TL.review_decomposition(e, "root", **ON_DRAFT)
    T.decompose(e, "root", _kids(40), accepted_risks=RISKS)
    e.wait_idle()
    for n in (41, 42) if held else ():      # …the second made over the first: a draft composed
        with pytest.raises(DraftUnreviewed):
            T.decompose(e, "root", _kids(n), accepted_risks=RISKS)
    keys = [f"undecided: [k0] {WORDS[:120]} {i}" for i in range(10)]
    for where, n in ((TaskId("root"), 30), *((TaskId(draft_record_key(HELD(e.drafts)("root"))), 41),) * held):
        rec = {**_record(n, keys, 12 if held else 30), "draft_key": e.draft_key("root")}
        e._storage.store_critique(where, json.dumps(rec))
    yield e, keys
    e.stop()
    mp.undo()


dev_shaped = pytest.fixture(scope="module")(_dev_shaped)
#: the same graph for the sweep, whose moves change it
swept = pytest.fixture(scope="module")(_dev_shaped)
#: …and the node's review with no act held over it, its answers' reasons said: read, and swept
_unheld = lambda tmp_path_factory: (yield from _dev_shaped(tmp_path_factory, False))
unheld, unheld_swept = pytest.fixture(scope="module")(_unheld), pytest.fixture(scope="module")(_unheld)


#: a verb's arguments on the fixture, by their names
ARGS = {"task_id": "root", "parent_id": "root", "root_id": "root", "children": [], "criterion": "g0",
        "why": "the pinned check reads the very output it names", "signal": "ACCEPT", "from_id": "k0", "to_id": "k1",
        "child_id": "k0", "criterion_name": G[0], "verdict": "PASS", "text": "a report of the run", "report_id": "r1",
        "how": "fixed in the run", "agent_id": "root-exec", "kind": "llm-executor", "accepted_risks": RISKS,
        "scope": [], "criteria": []}


@pytest.fixture(scope="module", params=["swept", "unheld_swept"])
def graph(request):
    """Each swept graph, set up before any test's own environment (`_door`), so its teardown restores none of it."""
    return request.getfixturevalue(request.param)


@pytest.mark.parametrize("verb", sorted(set(TL.TOOLS) - ROOMY, key=lambda v: (v not in READS, v)))   # …reads first
def test_every_verb_answers_a_dev_shaped_graph_within_the_bound(graph, monkeypatch, verb):
    """The bound is checked, never cut: a verb whose answer outgrows it here gets a digest of its own."""
    e, _ = graph
    for at in ("gfso.tools_llm", "gfso.decompose", "gfso.decompose.loop", "gfso.decompose.planning"):
        monkeypatch.setattr(f"{at}.llm_factory", lambda *a, **k: Checker("sufficient", set(G)))
    sig = inspect.signature(TL.TOOLS[verb]).parameters
    args = {k: ARGS[k] for k, p in sig.items() if k in ARGS and p.default is inspect.Parameter.empty}
    said = _call(e, verb, args)
    assert len(said) <= LIMIT, (verb, len(said), [(ln[:60], len(ln)) for ln in said.splitlines() if len(ln) > 300])


def test_the_review_read_says_each_open_finding_its_reason_and_part_and_each_answer(dev_shaped):
    """A held act's answers are its author's own words: said by key and author, their reasons by their section; the
    open findings with theirs."""
    e, keys = dev_shaped
    said = _call(e, "get_review", {"task_id": "root"})
    assert all(k in said for k in keys) and "admits 3:" in said and "answered 11|user" in said, said
    assert "a fact " not in said and "reasons: get_review(task_id=root, section=draft_review/review/disputes)" in said
    assert "a fact 3:" in _call(e, "get_review", {"task_id": "root", "section": "draft_review/review/disputes"})
    assert "reads it as it is kept" in said and "parts_obligations 41" in said and WORDS * 4 not in said, said
    assert re.search(r"^composed: <\d+ chars> — get_review\(task_id=root, section=draft_review/composed\)$", said,
                     re.M), said


def test_with_no_act_held_each_reason_is_said_once_with_the_keys_it_answers(unheld):
    said = _call(unheld[0], "get_review", {"task_id": "root"})
    assert all(f"answered {i}" in said for i in range(30)), said
    assert all(said.count(f"a fact {i}:") == 1 for i in range(4)) and len(said) <= LIMIT, (len(said), said)


@pytest.mark.parametrize("n, said_as", [(12, "reasons: get_review(task_id=p, section=review/disputes)"),
                                         (30, "answered: <30> — get_review(task_id=p, section=review/disputes)")])
def test_answers_past_the_bound_are_keyed_then_counted_their_reasons_read_by_their_section(n, said_as):
    """Answers each of its own reason beside 10 open findings: past the bound each answer is said by its key and author,
    the reasons by their section; past that, counted; the findings said with theirs."""
    keys = [f"undecided: [k0] {WORDS[:120]} {i}" for i in range(10)]
    rec = _record(3, keys, n, reasons=n)
    for verb, out in (("get_review", {"task_id": "p", "review": rec, "open_findings": keys}),
                      ("review_decomposition", {**rec, "open_findings": keys, "execution_admitted": False})):
        said = X.answer_text(verb, out, {"task_id": "p"})
        assert said_as in said and "a fact " not in said, said
        assert n > 12 or all(f"answered {i}|{ME}" in said for i in range(n)), said
        assert all(k in said for k in keys) and "admits 3:" in said and len(said) <= LIMIT, (verb, len(said))


def test_open_findings_past_the_bound_say_the_reasons_that_fit_and_name_the_rest():
    """23 open findings of ~550 chars each on the dev graph's `dir_dev_on_gfso`: every key said, the reasons as far as
    half the bound holds them, the rest read by their sections."""
    keys = [f"undecided: [k0] {WORDS[:120]} {i}" for i in range(30)]
    out = {"task_id": "p", "review": _record(3, keys, 30, reasons=30), "open_findings": keys}
    said = X.answer_text("get_review", out, {"task_id": "p"})
    assert all(k in said for k in keys) and "admits 0:" in said and "admits 29:" not in said, said
    left = "get_review(task_id=p, section=review/criteria_verdicts), get_review(task_id=p, section=review/undecided_"
    assert f"reasons_left: {left}obligations)" in said and len(said) <= LIMIT, (len(said), said)


def test_whole_lists_the_sections_and_a_section_is_read_by_itself_paged(dev_shaped):
    e, _ = dev_shaped
    whole = _call(e, "get_review", {"task_id": "root", "whole": True})
    assert len(whole) <= LIMIT and "# sections" in whole, whole
    assert re.search(r"^draft_review/review/parts_obligations\|41\|\d+$", whole, re.M), whole
    one = _call(e, "get_review", {"task_id": "root", "section": "draft_review/review/parts_obligations"})
    at = re.search(r"section=(draft_review/review/parts_obligations:(\d+))\)$", one, re.M)
    assert at and "part: k1" in one and "part: k40" not in one and len(one) <= LIMIT, one
    assert "section=draft_review/review/parts_obligations/0)" in one, "an entry past a page was said whole"
    on = _call(e, "get_review", {"task_id": "root", "section": at[1]})
    assert (f"\nk{at[2]}|" in on or f"part: k{at[2]}" in on) and "part: k1\n" not in on and len(on) <= LIMIT, on
    assert "Made over" in _call(e, "get_review", {"task_id": "root", "section": "draft_review/composed"})


def test_an_answer_with_no_act_held_is_said_with_its_reason():
    rec = {"semantic_covered": False, "disputes": {"g": {"why": "a fact the plan carries", "by": "user"}}}
    said = X.answer_text("get_review", {"task_id": "p", "verified": True, "review": rec}, {"task_id": "p"})
    assert "g|a fact the plan carries|user" in said, said


@pytest.fixture(scope="module")
def holder(tmp_path_factory):
    """A holder as the development graph's `engineering` (2026-12-07): nodes taken, each stated in paragraphs with a
    dozen criteria, 27 of them with a split of his held for its review, and 133 more offered to him."""
    mp = pytest.MonkeyPatch()
    mp.setenv("GFSO_L2_GATE", "1")
    mp.setenv("GFSO_DATA_DIR", str(tmp_path_factory.mktemp("data")))
    mp.setattr(S, "_principal_of", lambda ctx: Principal(ME, (ME,), "test", "test"))
    mp.setattr(TL, "llm_factory", lambda *a, **k: Checker("sufficient", {"g"}))
    e = make_engine(llm=None, check_interval=10_000, state_timeout=0)
    e.start()
    root = lambda: (T.create_task(e, "root", {"description": "the goal", "accepted_risks": RISKS,
                                              "criteria": [criterion("g")]}, ME), e.wait_idle())
    root()
    TL.review_decomposition(e, "root", **ON_DRAFT)
    root()
    T.signal(e, "root", "ACCEPT", ME)
    e.wait_idle()
    said = lambda i: chr(10).join([f"His request {i}: «{WORDS}»"] + [WORDS] * 3)
    parts = [{"task_id": f"root.d{i}", "assignee": ME, "covers": ["g"],
              "spec": {"description": said(i), "accepted_risks": RISKS,
                       "criteria": [criterion(f"c{i}_{j}", WORDS) for j in range(12)]}} for i in range(172)]
    with pytest.raises(DraftUnreviewed):
        T.decompose(e, "root", parts, accepted_risks=RISKS)
    TL.review_decomposition(e, "root", **ON_DRAFT)
    T.decompose(e, "root", parts, accepted_risks=RISKS)
    e.wait_idle()
    for i in range(12 + 27):
        T.signal(e, f"root.d{i}", "ACCEPT", ME)
    e.wait_idle()
    for i in range(12, 12 + 27):    # …27 splits of his held for their review, as the dev graph's 27 held acts
        with pytest.raises(DraftUnreviewed):
            T.decompose(e, f"root.d{i}", [{"task_id": f"root.d{i}.p", "assignee": ME, "covers": [f"c{i}_{j}"
                                                                                                for j in range(12)],
                                           "spec": {"description": "a part", "accepted_risks": RISKS,
                                                    "criteria": [criterion("p")]}}], accepted_risks=RISKS)
    yield e
    e.stop()
    mp.undo()


def _reads(e, verb, *calls) -> list[str]:
    """`verb` called in one session, once per arguments given — the conversation an agent reads it in."""
    async def go():
        async with create_connected_server_and_client_session(create_server(e)._mcp_server) as c:
            return ["".join(x.text for x in (await c.call_tool(verb, args)).content) for args in calls]
    return anyio.run(go)


def test_a_holders_frontier_past_its_opening_is_read_within_the_bound(holder):
    """The taken statements are said once a conversation, at its opening; every later read is within the bound, its
    own held acts counted by kind, its other steps said."""
    _, later = _reads(holder, "next_steps", {}, {})
    assert len(later) <= LIMIT, (len(later), [(ln[:60], len(ln)) for ln in later.splitlines() if len(ln) > 300])
    assert "# taken (40): " in later and "# offers (133)" in later and "# held acts of yours (27)" in later, later


def test_the_opening_read_says_every_taken_nodes_statement(holder):
    """12-05: the opening carries what the taken nodes answer to — each description and criterion text."""
    opening, _ = _reads(holder, "next_steps", {}, {})
    assert all(f"His request {i}:" in opening for i in range(12)) and "c11_0: " in opening, opening[:3000]


def test_a_key_no_path_can_write_is_read_by_its_place():
    out = {"task_id": "p", "review": {"disputes": {"a/b": {"why": "x" * 9000}, "c:12": {"why": "y" * 9000}}}}
    listed = X.answer_text("get_review", out, {"task_id": "p"}, whole=True)
    assert "review/disputes/#0|" in listed and "review/disputes/#1|" in listed, listed
    assert "x" * 9000 in X.answer_text("get_review", out, {"task_id": "p"}, section="review/disputes/#0")
    assert "y" * 9000 in X.answer_text("get_review", out, {"task_id": "p"}, section="review/disputes/#1")


def test_a_findings_reason_is_its_own_whatever_was_answered_before_it():
    """Each finding's text is read off the record's own findings (`review.finding_texts`), never paired by its place:
    an answered finding before an open one leaves the open one its own reason."""
    rec = {"semantic_covered": False, "disputes": {"g": {"why": "answered"}},
           "criteria_verdicts": [{"criterion": "g", "verdict": "insufficient", "why": "g is not pinned"},
                                 {"criterion": "h", "verdict": "insufficient", "why": "h is not pinned"}],
           "undecided_obligations": [{"obligation": "[k1] it holds", "admits": "nothing pins it", "part": "k1"}]}
    said = X.answer_text("get_review", {"task_id": "p", "review": rec, "open_findings": finding_keys(rec)},
                         {"task_id": "p"})
    assert "h|insufficient: h is not pinned" in said and "undecided: [k1] it holds|nothing pins it" in said, said
    assert "g|insufficient" not in said, said


def test_each_conflict_is_said_with_its_own_reason():
    """Two conflicts between the same sides are two findings, each keyed by its reason (`review.finding_keys`)."""
    rec = {"semantic_covered": False, "conflicts": [{"between": ["a", "b"], "why": "a writes what b deletes"},
                                                    {"between": ["a", "b"], "why": "b reads before a writes"}]}
    keys = finding_keys(rec)
    said = X.answer_text("get_review", {"task_id": "p", "review": rec, "open_findings": keys}, {"task_id": "p"})
    assert len(keys) == 2 and all(f"{k}|{c['why']}" in said for k, c in zip(keys, rec["conflicts"])), said


def test_a_chapter_of_the_canon_is_answered_whole(engine):
    """Nothing is cut by size: `canon(section="12")` answers the chapter as it is written."""
    said = _call(engine, "canon", {"section": "12"})
    assert said == X.answer_text("canon", TL.TOOLS["canon"](engine, section="12")) and len(said) > LIMIT, len(said)


def _pages(out: dict, first: str) -> dict:
    """Every page a reader reaches from `section=first` by the reads each page names — {section: its text}."""
    seen, todo = {}, [first]
    while todo:
        at = todo.pop()
        if at not in seen:
            seen[at] = X.answer_text("get_review", out, {"task_id": "p"}, section=at)
            todo += re.findall(r"section=([^)]+)\)", seen[at])
    return seen


def test_no_section_read_is_past_the_bound_an_entry_past_it_is_paged_into():
    """An entry too big for a page is named by its path and size and read by its own entries, a text by its lines and
    their pieces: every page a reader reaches is within the bound (measured 2026-12-07: `section=review/disputes` 52 KB,
    `review/read` 164 KB, `draft_review:6` 748 KB)."""
    out = {"task_id": "p", "review": {
        "disputes": {"a long answer": {"why": "w" * 50_000, "by": ME}, "a short one": {"why": "s", "by": ME}},
        "read": {"children": {f"k{i}": {"goal": "g" * 3000, "criteria": {"c": ["c" * 2000, []]}} for i in range(40)},
                 "context": "x" * 30_000}}}
    for first in ("review/disputes", "review/read", "review:0", "review"):
        pages = _pages(out, first)
        assert all(len(t) <= LIMIT for t in pages.values()), {k: len(t) for k, t in pages.items() if len(t) > LIMIT}
    said = "".join(_pages(out, "review/disputes").values())
    assert said.count("w") >= 50_000 and "a short one" in said, len(said)


def test_a_page_is_bounded_as_it_is_said_its_long_keys_repeated():
    """A page measured by the record's size said its long keys as headings again at every level: 16 KB on the dev
    graph's `dir_canon_formal` (`review/disputes/<key>/about/deciders`: a criterion's text, its checks under it)."""
    key = "a/criterion of the direction, as the person put it, read against its pinned check " * 2
    out = {"task_id": "p", "review": {"deciders": {f"{key}{i}": [f"the criterion {i}", [[i, "b", "c", []]] * 6]
                                                   for i in range(80)}}}
    pages = _pages(out, "review/deciders")
    assert all(len(t) <= LIMIT for t in pages.values()), {k: len(t) for k, t in pages.items() if len(t) > LIMIT}
    assert all(f"{key}{i}" in "".join(pages.values()) for i in range(80))


def test_a_key_written_as_a_place_hides_no_entry():
    out = {"task_id": "p", "review": {"d": {"#1": "the key #1 " * 900, "x/y": "the key x/y " * 900}}}
    assert "the key x/y" in X.answer_text("get_review", out, {"task_id": "p"}, section="review/d/#1")
    assert "the key #1" in X.answer_text("get_review", out, {"task_id": "p"}, section="review/d/#0")


def test_a_key_that_does_not_come_back_as_written_is_read_by_its_place():
    out = {"task_id": "p", "review": {"disputes": {"a\\b": {"why": "x" * 9000}, " padded ": {"why": "y" * 9000}}}}
    listed = X.answer_text("get_review", out, {"task_id": "p"}, whole=True)
    assert "review/disputes/#0|" in listed and "review/disputes/#1|" in listed, listed
    assert "x" * 8000 in "".join(_pages(out, "review/disputes/#0").values())
    assert "y" * 8000 in "".join(_pages(out, "review/disputes/#1").values())


def test_held_acts_are_counted_by_what_each_awaits():
    """Each held act's next move is seen: no review read it, or its findings stand open — counted apart, ids listed."""
    def step(i, unread):
        tid = f"r.h{i}"
        missing = F.said("REVIEW_UNREAD", id=tid) if unread else F.said(
            "REVIEW_UNANSWERED", id=tid, **F.listing("k", ["k"], f"get_review('{tid}')"))
        return {"task_id": tid, "name": f"H{i}", "action": "review", "mine": True, "performed_by": ME,
                "held": "a split's admission", "directive": F.said("HELD_ON", kind="A SPLIT'S ADMISSION", id=tid)
                + missing + F.said("LANDS_SENT", id=tid)}
    said = frontier_digest({"complete": False, "steps": [step(i, i < 3) for i in range(7)]}, "r", ME)
    assert "a split's admission (3): h0, h1, h2" in said and "a split's admission (4): h3, h4, h5, h6" in said, said
    assert "Run `review_decomposition('<id>', draft=true)`" in said, said
    assert "`dispute_finding('<id>', <key>, <why>, draft=true)`" in said, said
