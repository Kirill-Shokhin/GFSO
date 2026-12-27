"""A criterion says only what its own pins decide (A1(i)): each clause of its description must have a pin of that
criterion that refuses the clause's falsifier. The authoring makes it so before the plan is written: a clause no pin of
it refuses that the person's words it quotes (`asked`) do not state is cut from the description by rule; one they state
is handed to the repair once, and else read at contact (§8.3). The review asks the same question: at a split such a
clause is the split's finding and holds its go; at an atomic goal it is residue read at contact, as the goal's own
unchecked words are. Measured 12-09: «путь разрешается один раз: проверка и сканирование — один и тот же путь» stood in a
criterion whose pins decided counts alone; the validator recorded ⊥ and the run waited twice for 55 minutes.

CONTROL: drop `_with_clauses_pinned` from `review_decomposition` → the review tests are red; drop `_clauses_of` from
`_Agreement.check` → the authoring tests are red."""
import json
import re

import pytest

import gfso.decompose as D
import gfso.tools as T
import gfso.tools_llm as TL
from gfso.core.graph.review import open_findings
from gfso.core.types import TaskId
from gfso.critic import runner as R
from gfso.decompose import artifact, planning
from gfso.decompose.loop import AGREE_SCHEMA
from tests.support import make_engine
from tests.test_decompose_loop import _graph_state
from tests.test_every_authoring_lands_through_the_gate import Checker
from tests.test_the_go_only_adds_to_the_plan import GOAL, _plan
from tests.engines import _engine

ROOT = TaskId("root")
X, Y = "counts match wc", "the path is resolved once"
BOTH = f"{X}; {Y}"
TWICE = "resolves the path twice"
ONCE = {"behaviour": "the path is opened once", "command": "strace -e openat ./wc2 a 2>&1 | grep -c ' a'", "expect": "1"}


class Model(Checker):
    """`Checker`'s readings, and the two this check makes: a description split into its clauses — X;Y into two —, and
    each falsifier run through the pins shown: every pin refuses a broken count; only a pin of ONCE refuses TWICE."""

    def __init__(self, **kw):
        super().__init__(**kw)
        self.split = []

    def complete(self, prompt, context=None, **kw):
        if R.CLAUSES_MARK in prompt:
            self.split.append(prompt)
            listed = re.findall(r"^(\d+)\. (.*)$", prompt.split(R.CLAUSES_MARK, 1)[1].split("\n\n", 1)[0], re.M)
            return json.dumps({"items": [{"n": n, "clauses": [
                {"clause": X, "admits": "a count differs from wc"}, {"clause": Y, "admits": TWICE}] if Y in o else [
                {"clause": o, "admits": f"breaks: {o}"}]} for n, o in listed]})
        if R.WITNESS_MARK in prompt:
            checks, results = prompt.split(R.WITNESS_MARK, 1)
            names = re.findall(r"^- (\S+):", checks, re.M)      # …each check by the label it is shown under
            once = [n for n in names if re.search(rf"^- {n}:(?:\n    .*)*strace", checks, re.M)]
            listed = re.findall(r"^(\d+)\. (.*)$", results.split("\n\n", 1)[0], re.M)
            return json.dumps({"results": [{"n": n, "fails": once if r == TWICE else names, "clause": "its expect"}
                                           for n, r in listed]})
        if "GOAL DECLARED ATOMIC" in prompt or "Decide: one unit of work" in prompt:
            return json.dumps({"verdict": "atomic", "why": "one program"})
        return super().complete(prompt, context, **kw)


def _criteria(description=BOTH):
    counts, errors = _plan()["root_criteria"]
    return [{**counts, "description": description}, errors]


@pytest.fixture
def e():
    e = make_engine(validate_signals=True)
    e.start()
    yield e
    e.stop()


def _named(e, model):
    """The review of the root: its critique, what it names of `counts`, and the findings it leaves open."""
    c = R.review_decomposition(e, ROOT, llm=model)
    rec = e.get_critique(ROOT)
    why = {v["criterion"]: v for v in rec["criteria_verdicts"]}.get("counts", {})
    return c, why, open_findings(rec)


def test_a_splits_criterion_with_an_unpinned_clause_is_the_reviews_finding_and_holds_its_go(e):
    plan = _plan()
    plan["root_criteria"] = _criteria()
    D.decompose_into(e, GOAL, spec=plan, llm=Model())
    assert len(e.graph.get_active_children(ROOT)) == 2
    _, why, left = _named(e, Model())
    assert why.get("verdict") == "insufficient" and f"«{Y}»" in why["why"] and f"«{X}»" not in why["why"], why
    assert "counts" in left


def test_an_atomic_goals_unpinned_clause_is_residue_read_at_contact(e):
    assert "error" not in T.create_task(e, "root", {"description": GOAL, "criteria": _criteria()})
    c, why, left = _named(e, Model())
    assert [g["obligation"] for g in c.residue] == [f"criterion counts: {Y}"], c.residue
    assert f"counts: {Y}" in e.get_critique(ROOT)["semantic_findings"] and why == {} and "counts" not in left


def test_a_criterion_whose_every_clause_is_pinned_is_no_finding(e):
    """CONTROL: the same words, a pin refusing Y beside the count's — nothing named, nothing held."""
    counts, errors = _criteria()
    assert "error" not in T.create_task(e, "root", {"description": GOAL,
                                                    "criteria": [{**counts, "check": [*counts["check"], ONCE]}, errors]})
    c, why, left = _named(e, Model())
    assert why == {} and not c.residue and "counts" not in left, (why, left)


def test_a_clause_that_gave_no_answer_is_said_on_the_review(e):
    """⊥ is no pin: the review says the criterion was not read, and reads it again."""
    class Silent(Model):
        def complete(self, prompt, context=None, **kw):
            return "no" if R.CLAUSES_MARK in prompt else super().complete(prompt, context, **kw)
    assert "error" not in T.create_task(e, "root", {"description": GOAL, "criteria": _criteria()})
    llm = Silent()
    _named(e, llm)
    assert "[not read — its clauses gave no answer" in e.get_critique(ROOT)["semantic_findings"]


class Author(Model):
    """The authoring's model: no contradiction; the person's words state a clause where they hold it; the repair does nothing,
    or — `pins` — adds the pin refusing Y."""

    def __init__(self, pins=False):
        super().__init__(names=("counts", "errors", "rc1", "rc2"))
        self.told, self.pins = [], pins

    def complete_structured(self, system, user, schema):
        if schema is AGREE_SCHEMA:
            return {"contradictions": []}
        if "# CLAUSES" in user:             # …whether the person's words state a clause
            words, clauses = user.split("# CLAUSES", 1)
            return {"items": [{"n": n, "stated": c in words} for n, c in re.findall(r"^(\d+)\. clause: (.*)$", clauses, re.M)]}
        self.told.append(user)
        if not self.pins:
            return {}
        rc = json.loads(json.dumps(_drafted(self.asked)["root_criteria"]))
        return {"root_criteria": [{**rc[0], "check": [*rc[0]["check"], ONCE]}, *rc[1:]]}


def _drafted(asked):
    s = _graph_state()
    s["root_criteria"][0] = {**s["root_criteria"][0], "description": BOTH, "asked": asked}
    for c in [*s["root_criteria"][1:], *(c for k in s["subtasks"] for c in k["criteria"])]:
        c["asked"] = "ship wc"
    return s


def _authored(e, task, asked="ship wc", **kw):
    """The authoring of a plan written from `task`, its criterion rc1 saying X;Y and quoting `asked`."""
    llm = Author(**kw)
    llm.asked = asked
    agree = D._Agreement(llm, e, "root", task, True, False)
    _, spec, problems = D._build_verified(_drafted(asked), "ship wc", e, "root", "exec-1", llm, agree=agree)
    return llm, spec["root_criteria"][0], problems


def test_a_clause_the_persons_words_do_not_state_is_cut_by_rule(e):
    llm, rc1, problems = _authored(e, "ship wc")
    assert Y not in rc1["description"] and X in rc1["description"], rc1
    assert not any(Y in t for t in llm.told) and not any(Y in p for p in problems), (llm.told, problems)


def test_a_clause_the_persons_words_state_is_pinned_by_the_repair(e):
    llm, rc1, problems = _authored(e, f"ship wc; {Y}", asked=f"ship wc; {Y}", pins=True)
    assert [t for t in llm.told if f"«{Y}»" in t], "the repairer is told the clause"
    assert ONCE in rc1["check"] and Y in rc1["description"] and not any(Y in p for p in problems), problems


def test_a_clause_the_request_states_beyond_the_words_its_criterion_quotes_is_kept_and_tried_once(e):
    """The criterion quotes «ship wc»; the request says Y elsewhere: his, never cut — the repair is told it once, and
    what it leaves is read at contact."""
    llm, rc1, problems = _authored(e, f"ship wc; and {Y}")
    assert len([t for t in llm.told if f"«{Y}»" in t]) == 1, "one pin attempt"
    assert Y in rc1["description"] and any(Y in p and "read at contact" in p for p in problems), problems


# — the 12-09 shape, through the plan and its go —

ASKED = "python exts.py КАТАЛОГ печатает"
ONCE_RU = "путь разрешается один раз"
SAYS = f"python exts.py КАТАЛОГ печатает число файлов; {ONCE_RU}: проверка и сканирование — один и тот же путь"


class Planner(Author):
    """`Author` over the 12-09 plan: its one criterion's two clauses, the second no pin decides."""

    def complete(self, prompt, context=None, **kw):
        if R.CLAUSES_MARK in prompt and ONCE_RU in prompt:
            return json.dumps({"items": [{"n": "1", "clauses": [
                {"clause": "python exts.py КАТАЛОГ печатает число файлов", "admits": "печатает не то число"},
                {"clause": ONCE_RU, "admits": TWICE}]}]})
        return super().complete(prompt, context, **kw)


def _exts():
    return {"name": "exts", "subtasks": [], "mappings": [], "deps": [], "accepted_risks": [],
            "root_criteria": [{"name": "counts", "description": SAYS, "asked": ASKED,
                               "check": [{"behaviour": "counts", "command": "python exts.py d", "expect": "1 .txt"}]}]}


def test_the_12_09_plan_no_longer_states_the_clause_and_its_go_lands(monkeypatch):
    monkeypatch.setenv("GFSO_L2_GATE", "1")
    llm = Planner()
    monkeypatch.setattr(D, "default_llm", lambda *a, **k: llm)
    monkeypatch.setattr(planning, "llm_factory", lambda *a, **k: llm)
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: llm)
    monkeypatch.setattr(D, "decompose_spec", lambda *a, **k: _exts())
    monkeypatch.setattr(D, "audit_fix", lambda *a, **k: {})          # …a repair that does nothing
    text = planning.author("Сделай утилиту: " + ASKED + ", сколько файлов с каждым расширением.", "m")
    (c,) = artifact.parse(text)["spec"]["root_criteria"]
    assert ONCE_RU not in c["description"] and "число файлов" in c["description"], c
    planning.mark_reviewed(text)
    g = _engine()
    try:
        out = TL.auto_decompose(g, plan=text)
        assert not out.get("held") and g.graph.get_task(ROOT) is not None, out
        (landed,) = g.graph.get_task(ROOT).spec.criteria
        assert ONCE_RU not in landed.description
    finally:
        g.stop()


def test_each_criterions_falsifiers_are_run_through_its_own_pins_alone(e):
    """What another criterion's pins refuse decides nothing here (A1(i)): it is not asked."""
    class Seen(Model):
        def complete(self, prompt, context=None, **kw):
            if R.WITNESS_MARK in prompt:
                self.witnessed.append(re.findall(r"^- (P\d+):", prompt.split(R.WITNESS_MARK)[0], re.M))
            return super().complete(prompt, context, **kw)
    assert "error" not in T.create_task(e, "root", {"description": GOAL, "criteria": _criteria()})
    llm = Seen()
    llm.witnessed = []
    read = R.unpinned_clauses(e, e.graph.get_task(ROOT), llm, [("root", c) for c in e.graph.get_task(ROOT).spec.criteria],
                              {}, "x")
    assert len(read) == 2 and llm.witnessed == [["P1"], ["P1"]], llm.witnessed


def test_findings_read_through_one_pin_set_are_witnessed_in_one_call(e):
    """The same pins in another order (`_pins_for` puts the named first) are one set, a call for all of its findings; a
    finding over other pins has its own. CONTROL: group by the finding, or by the pins as listed → red."""
    class Seen(Model):
        def complete(self, prompt, context=None, **kw):
            checks, results = prompt.split(R.WITNESS_MARK, 1)
            self.witnessed.append((len(re.findall(r"^- P\d+:", checks, re.M)),
                                   re.findall(r"^\d+\. (.*)$", results.split("\n\n", 1)[0], re.M)))
            return super().complete(prompt, context, **kw)
    assert "error" not in T.create_task(e, "root", {"description": GOAL, "criteria": _criteria()})
    task = e.graph.get_task(ROOT)
    counts, errors = [("root", c) for c in task.spec.criteria]
    over = {"a": [counts, errors], "b": [errors, counts], "c": [counts]}
    asked = [{"part": None, "obligation": o, "clauses": [{"clause": o, "admits": f"breaks {o}"}]} for o in over]
    llm = Seen()
    llm.witnessed = []
    R._witness(e, task, llm, asked, {R._held(g): over[g["obligation"]] for g in asked}, "x")
    assert sorted(llm.witnessed) == [(1, ["breaks c"]), (2, ["breaks a", "breaks b"])], llm.witnessed
    assert [g["clauses"][0]["_verdict"][0] for g in asked] == [["counts", "errors"], ["counts", "errors"], ["counts"]]
