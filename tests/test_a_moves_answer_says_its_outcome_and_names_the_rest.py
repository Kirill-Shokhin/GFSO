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

Since the regulation of the door's answers (`docs/door_answers.md`, 12-09) a move answers its outcome alone — no
other party's move, no `next` —, an act held for its review answers in the held act's form with what it changed on a
line of its own, and a review's first read is its count: the checks of the review's digest (its reasons keyed, then
counted) and of a holder's frontier went with them; the checks of a section read by its path stand.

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
from gfso.core.graph.review import draft_record_key
from gfso.core.types import TaskId
from gfso.engine.moves import READS
from gfso.engine.validation import DraftUnreviewed
from gfso.mcp import text as X
from gfso.mcp.server import create_server
from tests.support import words_read, DENIAL_ENTRY, criterion, make_engine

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
                           "conflicts": [], "gaps": [], "obligations": [], "decided": [], **words_read(prompt)})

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
    assert said.startswith("held · ") and said.count("review_decomposition(task_id=root, draft=true)") == 1, said
    assert "by this one: children k12 added; mappings k12 added." in said, said
    assert f"{G[0]}→k0" not in said and "→k12" not in said, "the composed draft was said"
    assert "lifts" not in said and len(said) < 1500, said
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


def test_a_dispute_says_what_it_disputed_and_names_the_drafts_list_left(engine, monkeypatch):
    _held(lambda: T.decompose(engine, "root", _kids(N), accepted_risks=RISKS))
    assert len(_review(engine, monkeypatch, "insufficient")["open_findings"]) == N
    again = _call(engine, "decompose", {"parent_id": "root", "children": _kids(N), "accepted_risks": RISKS})
    assert f"awaits answers to {N}" in again and G[5] not in again, again
    said = _call(engine, "dispute_finding", {"task_id": "root", "criterion": G[0],
                                             "why": "the pinned check of c0 reads the very output g0 names", **ON_DRAFT})
    assert said == f"accepted · review: open {N - 1}", said
    assert G[5] not in said, "the open findings were listed"
    for g in G[1:-2]:
        T.dispute_finding(engine, "root", g, "the pinned check of c0 reads the very output it names", **ON_DRAFT)
    last = _call(engine, "dispute_finding", {"task_id": "root", "criterion": G[-2],
                                             "why": "the pinned check of c0 reads the very output it names", **ON_DRAFT})
    assert last == "accepted · review: open 1", last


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
    assert mine == "accepted · EXECUTING", mine
    monkeypatch.setattr(S, "_principal_of", lambda ctx: Principal("bob", ("bob",), "test", "test"))
    T.signal(engine, "k3", "ACCEPT", "bob")
    engine.wait_idle()
    theirs = _call(engine, "signal", {"task_id": "k3", "signal": "DELIVER", "result": "done", "self_validation": "PASS"})
    assert theirs.startswith("accepted · VALIDATING") and "k0" not in theirs and "next" not in theirs, theirs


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


def test_whole_lists_the_sections_and_a_section_is_read_by_itself_paged(dev_shaped):
    e, _ = dev_shaped
    whole = _call(e, "get_review", {"task_id": "root", "whole": True})
    assert len(whole) <= LIMIT, whole
    assert re.search(r"^draft_review/review/parts_obligations · 41 entries · \d+ chars$", whole, re.M), whole
    one = _call(e, "get_review", {"task_id": "root", "section": "draft_review/review/parts_obligations"})
    at = re.search(r"section=(draft_review/review/parts_obligations:(\d+))\)$", one, re.M)
    assert at and "part: k1" in one and "part: k40" not in one and len(one) <= LIMIT, one
    assert "section=draft_review/review/parts_obligations/0)" in one, "an entry past a page was said whole"
    on = _call(e, "get_review", {"task_id": "root", "section": at[1]})
    assert (f"\nk{at[2]}|" in on or f"part: k{at[2]}" in on) and "part: k1\n" not in on and len(on) <= LIMIT, on
    assert "Made over" in _call(e, "get_review", {"task_id": "root", "section": "draft_review/composed"})


def test_a_key_no_path_can_write_is_read_by_its_place():
    out = {"task_id": "p", "review": {"disputes": {"a/b": {"why": "x" * 9000}, "c:12": {"why": "y" * 9000}}}}
    listed = X.answer_text("get_review", out, {"task_id": "p"}, whole=True)
    assert "review/disputes/#0 · " in listed and "review/disputes/#1 · " in listed, listed
    assert "x" * 9000 in X.answer_text("get_review", out, {"task_id": "p"}, section="review/disputes/#0")
    assert "y" * 9000 in X.answer_text("get_review", out, {"task_id": "p"}, section="review/disputes/#1")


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
    assert "review/disputes/#0 · " in listed and "review/disputes/#1 · " in listed, listed
    assert "x" * 8000 in "".join(_pages(out, "review/disputes/#0").values())
    assert "y" * 8000 in "".join(_pages(out, "review/disputes/#1").values())


