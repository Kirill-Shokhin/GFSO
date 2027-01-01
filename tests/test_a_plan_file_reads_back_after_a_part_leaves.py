"""A plan's file written after a repair or a note's round took a part out reads back as a plan: no criterion in it reads a part it has
not. Where the plan itself names the producer now — the part given back under its id, or the one part the gone part's whole text stands
in — the criterion reads that one (§2.7); elsewhere it stands naming none, and the review's line says so, which holds nothing (§20.10):
the go is given where it would be had nothing been said.

CONTROL: see `tests/test_a_criterion_outlives_the_part_it_depended_on.py`."""
import copy
import random

import pytest

from gfso import tools_llm as TL
from gfso.config import CALLER, Principal
from gfso.core.types import TaskId
from gfso.decompose import planning
from gfso.decompose.cuts import Cuts
from gfso.decompose.extract import extract_spec
from gfso.decompose.producers import with_producers
from tests.engines import _engine
from tests.test_an_over_strict_goal_is_repaired_at_the_goal import REFUSED, crit
from tests.test_his_demand_is_not_cut_from_a_part import LIB, drafted, filed, plans  # noqa: F401
from tests.test_the_go_only_adds_to_the_plan import _probe

LINE = "[reported, not gating — a dependency] criterion i1 of io read the result of core, which left the plan; no part is named as giving it"
#: a check the go refuses, so that a repair runs before the build
BAD = {**LIB, "name": "bad", "check": [_probe("cat {inputs}/none.txt")]}
#: what the part that leaves says, no word of the person's: its own sentence leaves with it
SAYS = "Counts bytes."
READ = {SAYS: [False], "columns line up": [True]}
#: a fold after which nothing is built: the criterion it adds to the goal is kept, and the admission refuses its check
UNBUILT = {"add_root_criteria": [crit("columns", "columns line up", REFUSED)], "add_mappings": [{"criterion": "columns", "child_id": "io"}]}


def seam(of, *reads, to="io"):
    return {"from": of, "to": to, "glue": "opens", "reads": list(reads or ["wc.c"])}


def leaves(plan, as_=None, says=SAYS, seams=(), io=None, **new) -> tuple:
    """(a fold's, a repair's answer) that takes `core` out of `plan` — given again as `as_`, described as `says`, with the
    fields `new` — and gives `io` again with the fields `io`."""
    core, reader = copy.deepcopy(plan["subtasks"])
    parts = [{**core, "id": as_, "description": says, "criteria": [c for c in core["criteria"] if c["name"] != "bad"], **new}] if as_ else []
    again, to = [{**reader, **io}] if io else [], {"criterion": "counts", "child_id": as_ or "io"}
    return ({"remove_subtask_ids": ["core"], "add_subtasks": parts, "update_subtasks": again, "add_mappings": [to], "add_deps": list(seams)},
            {"remove_subtask_ids": ["core"], "subtasks": parts + again, "mappings": [to, {"criterion": "errors", "child_id": "io"}],
             "deps": list(seams)})


def by_note(plans, **how):
    plan = drafted(says=(SAYS,))
    return plans.refine(filed(plan), READ, leaves(plan, **how)[0], finds={})


def by_a_notes_repair(plans, **how):
    plan = drafted(BAD, says=(SAYS,))
    return plans.refine(filed(plan), READ, {}, finds={}, repairs=[leaves(plan, **how)[1]])


def by_an_authorings_repair(plans, **how):
    plan = drafted(BAD, says=(SAYS,))
    return plans.author(plan, READ, leaves(plan, **how)[1], finds={})


def unbuilt(plans, **how):
    plan = drafted(says=(SAYS,))
    fold = leaves(plan, **how)[0]
    return plans.refine(filed(plan), READ, {**fold, **UNBUILT, "add_mappings": [*fold["add_mappings"], *UNBUILT["add_mappings"]]},
                        "line the columns up", finds={})


ROUNDS = pytest.mark.parametrize("round_", [by_note, by_a_notes_repair, by_an_authorings_repair, unbuilt], ids=lambda f: f.__name__)


def of(p, name="i1", part="io") -> dict:
    """The criterion `name` of `part` in the file's plan, every producer named there being a part its reader waits on."""
    parts = {k["id"]: {c["name"]: c for c in k["criteria"]} for k in p["spec"]["subtasks"]}
    named = {(c["depends_on"], k) for k, cs in parts.items() for c in cs.values() if "depends_on" in c}
    assert {f for f, _ in named} <= set(parts) and named <= {(d["from"], d["to"]) for d in p["spec"]["deps"]}
    return parts[part][name]


def reported(p) -> list:
    return [x for x in p["review"].get("semantic_findings", "").splitlines() if "a dependency" in x]


def went(text):
    """The project an agent's go over the file made; None where the go was refused."""
    planning.mark_reviewed(text)
    e, token = _engine(), CALLER.set(Principal("engineering", ("engineering",), "tok-eng", "token"))
    try:
        out = TL.auto_decompose(e, plan=text)
    except ValueError as no:
        assert "refused as it stands" in str(no), no
        return None
    finally:
        CALLER.reset(token)
    return None if out.get("refused") or out.get("error") else e


def given(text) -> int:
    """How many nodes that project has; 0 for none."""
    return len(list(e.graph.all_tasks())) if (e := went(text)) else 0


@ROUNDS
def test_a_result_no_part_is_named_as_giving_is_reported_and_holds_nothing(plans, round_):
    p, _, text = round_(plans)
    assert [k["id"] for k in p["spec"]["subtasks"]] == ["io"], "the case itself"
    assert "depends_on" not in of(p) and reported(p) == [LINE] and not p["review"].get("undecided_obligations")
    if round_ is not unbuilt:           # …whose goal keeps what the admission refuses, and that holds it
        assert p["review"]["semantic_covered"] and given(text) == 2


@ROUNDS
@pytest.mark.parametrize("says", [SAYS, f"{SAYS} It is the kernel."], ids=["as it was", "with more"])
def test_a_part_given_again_under_a_new_id_is_read_under_it(plans, round_, says):
    p, _, text = round_(plans, as_="kern", says=says)
    assert of(p)["depends_on"] == "kern" and not reported(p) and (round_ is unbuilt or given(text) == 3)


@ROUNDS
def test_a_part_given_back_under_its_id_is_read_as_before(plans, round_):
    p, _, text = round_(plans, as_="core", says="Tallies input.", seams=[seam("core")])
    assert of(p)["depends_on"] == "core" and not reported(p) and (round_ is unbuilt or given(text) == 3)


@ROUNDS
def test_a_part_merged_into_its_reader_leaves_it_nothing_to_wait_for(plans, round_):
    p, _, text = round_(plans, io={"description": f"opens files and stdin. {SAYS}"})
    assert "depends_on" not in of(p) and not reported(p) and (round_ is unbuilt or given(text) == 2)


@ROUNDS
def test_a_part_written_anew_is_no_producer_by_its_seam_alone(plans, round_):
    """The seam stands, and the plan says nowhere that it carries what the gone one gave."""
    p, _, text = round_(plans, as_="kern", says="Tallies input.", seams=[seam("kern", "kern.c")], writes=["kern.c"])
    assert "depends_on" not in of(p) and reported(p) == [LINE] and (round_ is unbuilt or given(text) == 3)


@ROUNDS
def test_a_reader_given_again_without_naming_its_producer_is_read_the_same(plans, round_):
    """A fold's schema has no field for the producer: written anew by one, the criterion names none."""
    (io,) = (k for k in drafted()["subtasks"] if k["id"] == "io")
    bare = [{k: v for k, v in c.items() if k != "depends_on"} for c in io["criteria"]]
    p, _, _ = round_(plans, io={"criteria": bare})
    assert reported(p) == [LINE]
    p, _, _ = round_(plans, as_="kern", io={"criteria": bare})
    assert of(p)["depends_on"] == "kern" and not reported(p)


def test_text_that_stands_in_two_parts_names_neither(plans):
    p, _, text = plans.refine(filed(drafted(says=(SAYS,))), READ, {**OUT, "add_subtasks": [
        {**drafted()["subtasks"][0], "id": k, "description": SAYS, "writes": [f"{k}.c"]} for k in ("a", "b")],
        "add_mappings": [{"criterion": "counts", "child_id": k} for k in ("a", "b", "io")]}, finds={})
    assert len(p["spec"]["subtasks"]) == 3 and "depends_on" not in of(p) and reported(p) == [LINE] and given(text) == 4


def test_a_part_that_waits_on_the_reader_is_no_producer_of_it(plans):
    p, _, text = by_note(plans, as_="kern", seams=[seam("io", "io.c", to="kern")])
    assert len(p["spec"]["subtasks"]) == 2, "the split stands: no ring was made of it"
    assert "depends_on" not in of(p) and reported(p) == [LINE] and given(text) == 3


def test_two_readers_are_not_sent_to_each_others_part(plans):
    """Each reads a part whose whole text went into the other: the first is sent there, and the second names none, for Dep has no ring."""
    plan = drafted(says=(SAYS,))
    core, io = plan["subtasks"]
    plan["subtasks"] += [{**copy.deepcopy(core), "id": "log", "description": "Writes a log."},
                         {**copy.deepcopy(io), "id": "out", "description": "Prints.", "criteria": [{**io["criteria"][0], "depends_on": "log"}], "runs": []}]
    plan["mappings"] += [{"criterion": "counts", "child_id": k} for k in ("log", "out")]
    plan["deps"].append(seam("log", to="out"))
    into = [{**io, "description": f"{io['description']}. Writes a log."}, {**plan["subtasks"][3], "description": f"Prints. {SAYS}"}]
    p, _, text = plans.refine(filed(plan), {**READ, "Writes a log.": [False]}, {
        "remove_subtask_ids": ["core", "log"], "update_subtasks": into, "add_mappings": [{"criterion": "counts", "child_id": "io"}]}, finds={})
    assert len(p["spec"]["subtasks"]) == 2 and of(p)["depends_on"] == "out" and "depends_on" not in of(p, part="out")
    assert reported(p) == [LINE.replace("of io", "of out").replace("of core", "of log")] and given(text) == 3


def test_the_line_is_shown_to_the_planner_and_at_the_go(plans, monkeypatch):
    monkeypatch.setenv("GFSO_L2_GATE", "1")
    _, _, text = by_note(plans)
    shown = TL._plan_written(text)
    assert LINE in shown["text"] and "refused_by_the_go" not in shown and shown["undecided_obligations"] == 0
    rec = went(text).get_critique(TaskId("root"))
    assert LINE in rec["semantic_findings"] and rec["semantic_covered"] and not rec["undecided_obligations"]
    p, llm, _ = plans.refine(text, READ, {"name": "x"}, finds={})
    assert "\n".join(map(str, llm.told)).count(LINE) == 1 and not reported(p), "said in the round it left, to the next one"


def anew(pid="kern", file="kern.c", **fields) -> dict:
    """A fold that gives the work to a part `pid` in new words, writing `file`, with its seam into the reader."""
    part = {**drafted()["subtasks"][0], "id": pid, "description": "Tallies input.", "writes": [file], **fields}
    return {"add_subtasks": [part], "add_mappings": [{"criterion": "counts", "child_id": pid}], "add_deps": [seam(pid, file)]}


def i1(**new) -> dict:
    return {**{k: v for k, v in drafted()["subtasks"][1]["criteria"][0].items() if k != "depends_on"}, **new}


def reader(*crits, gone=(), **fields) -> dict:
    """A fold that writes `io` again with `crits`, as the fold's schema has them: no producer named."""
    return {"update_subtasks": [{**drafted()["subtasks"][1], "criteria": list(crits or [i1()]), **fields}],
            "remove_subtask_criteria": [{"child_id": "io", "criterion": n} for n in gone]}


OUT = {"remove_subtask_ids": ["core"], "add_mappings": [{"criterion": "counts", "child_id": "io"}]}
MAKE, OWN = _probe("make test"), _probe("./io_alone")


@ROUNDS
def test_two_criteria_read_the_part_given_again_by_one_seam(plans, round_):
    p, _, _ = round_(plans, as_="kern", io={"criteria": [i1(depends_on="core"), i1(name="i2", depends_on="root.core", check=[OWN])]})
    assert of(p)["depends_on"] == of(p, "i2")["depends_on"] == "kern"
    assert [(d["from"], d["to"]) for d in p["spec"]["deps"]] == [("kern", "io")]


@ROUNDS
def test_a_part_named_by_its_id_in_the_graph_is_read_by_the_files(plans, round_):
    p, _, _ = round_(plans, as_="kern", says="Tallies input.", seams=[seam("kern")], io={"criteria": [i1(depends_on="root.kern")]})
    assert of(p)["depends_on"] == "kern" and not reported(p)


@pytest.mark.parametrize("more", [{}, UNBUILT], ids=["built", "unbuilt"])
def test_a_producer_that_was_never_a_part_is_said_to_be_none(plans, more):
    p, _, _ = plans.refine(filed(drafted(says=(SAYS,))), READ, {**reader(i1(depends_on="nope")), **more}, finds={})
    assert "depends_on" not in of(p) and reported(p) == [LINE.replace("of core, which left the plan", "of nope, which is no part of it")]


@pytest.mark.parametrize("round_", [by_note, by_an_authorings_repair], ids=lambda f: f.__name__)
def test_the_review_reads_the_plan_the_file_holds(plans, monkeypatch, round_):
    read, review = [], planning._review
    monkeypatch.setattr(planning, "_review", lambda e, rid, *a, **k: read.append(extract_spec(e, str(rid))) or review(e, rid, *a, **k))
    p, _, _ = round_(plans, as_="kern")
    (of_it,) = ([c.get("depends_on") for k in x["subtasks"] for c in k["criteria"] if c["name"] == "i1"] for x in read)
    assert of_it == ["kern"] and {(d["from"], d["to"]) for d in read[0]["deps"]} == {(d["from"], d["to"]) for d in p["spec"]["deps"]}


def test_a_plan_with_two_parts_of_one_id_keeps_both():
    """The reader refuses such a file and says so; a part dropped here would leave nothing to say."""
    plan = drafted()
    plan["subtasks"].append({**plan["subtasks"][1], "description": "another"})
    assert [k["description"] for k in with_producers(plan, Cuts({}, []))[0]["subtasks"]] == [k["description"] for k in plan["subtasks"]]


def _plan(change=lambda parts, plan: None) -> dict:
    plan = drafted(says=(SAYS,))
    change({k["id"]: k for k in plan["subtasks"]}, plan)
    return plan


def _lines(parts, plan):
    """A part more, `lines`, whose seam into `io` stands beside that of `core`."""
    plan["subtasks"].append({**copy.deepcopy(parts["core"]), "id": "lines", "description": "Counts lines.", "writes": ["lines.c"]})
    plan["mappings"].append({"criterion": "counts", "child_id": "lines"})
    plan["deps"] += [seam("lines", "lines.c"), seam("core", to="lines")]


def _makes(parts, plan):
    """`io` and a part more, `out`, which never read `core`, run one command."""
    parts["io"]["criteria"][0]["check"].append(MAKE)
    plan["subtasks"].append({**copy.deepcopy(parts["io"]), "id": "out", "description": "Prints.", "writes": ["out.c"], "runs": [],
                             "criteria": [i1(name="o1", description="prints", check=[MAKE])]})
    plan["mappings"].append({"criterion": "counts", "child_id": "out"})


def _sibling(parts, plan):
    parts["io"]["criteria"][0]["check"].append(MAKE)
    parts["io"]["criteria"].append(i1(name="i2", description="builds", check=[MAKE]))


def _script(says) -> dict:
    return {**_probe("sh {inputs}/t.sh"), "inputs": {"t.sh": says}}


TALLIES = {**_plan(_lines)["subtasks"][2], "description": "Counts lines and tallies input.", "writes": ["lines.c", "wc.c"]}
ROWS = lambda part, *reads: {"remove_subtask_ids": ["lines"], "add_subtasks": [{**part, "id": "rows"}],     # noqa: E731
                             "add_mappings": [{"criterion": "counts", "child_id": "rows"}], "add_deps": [seam("rows", *reads)]}
KERN = {**OUT, **anew()}
NO_SEAM = {**KERN, "add_deps": []}
SEAM = {"add_deps": [seam("kern", "kern.c")]}
RESPELT = [_probe("LC_ALL=C ./io_test {inputs}/a.c")]
RENAMED = reader(i1(name="i2", description="opens them"), gone=["i1"])
#: histories of two outside readings of this rule: (the plan, its rounds, the nodes its go makes — 0 where it is refused by another rule)
HISTORIES = {
    "C": (_plan(), [KERN, SEAM, {"name": "x"}], 3),
    "C2": (_plan(), [NO_SEAM, SEAM], 3),
    "C3": (_plan(), [OUT, anew()], 3),
    "C5": (_plan(lambda parts, plan: plan["deps"][0].pop("reads")), [OUT, anew(file="wc.c")], 3),
    "C6": (_plan(), [OUT, {**anew(), **reader(i1(depends_on="kern"))}], 3),
    "C7": (_plan(), [KERN, {**anew("core"), "remove_subtask_ids": ["kern"]}], 3),
    "C8": (_plan(), [{**KERN, **reader()}, SEAM], 3),
    "B": (_plan(), [OUT, reader(i1(name="i2", check=[*i1()["check"], _probe("./io_more")]), gone=["i1"])], 2),
    "B2": (_plan(), [OUT, RENAMED], 2),
    "B3": (_plan(), [{**OUT, **RENAMED}], 2),
    "B4": (_plan(), [OUT, reader(i1(check=[OWN]), i1(name="i2", description="reads it"))], 2),
    "A": (_plan(), [OUT, reader(i1(check=[{**i1()["check"][0], "command": i1()["check"][0]["command"] + " "}]))], 2),
    "A2": (_plan(), [OUT, reader(i1(check=RESPELT))], 2),
    "D": (_plan(), [{**KERN, "add_deps": [seam("kern", "wc.c")]}], 0),
    "D2": (_plan(), [{**KERN, "add_subtasks": [{k: v for k, v in KERN["add_subtasks"][0].items() if k != "writes"}], "add_deps": [seam("kern", "wc.c")]}], 3),
    "E": (_plan(), [reader(), OUT], 2),
    "F": (_plan(lambda parts, plan: parts["io"]["criteria"][0].pop("depends_on")), [OUT], 2),
    "H": (_plan(), [OUT, {**anew("core", "man.txt", description="Writes the manual."), "add_deps": []}], 0),
    "S1": (_plan(_makes), [{**OUT, **reader(i1(check=[OWN]))}, {"name": "x"}], 3),
    "S2": (_plan(_sibling), [{**OUT, **reader(i1(name="i2", description="builds", check=[MAKE]), gone=["i1"])}], 2),
    "S3": (_plan(lambda parts, plan: parts["io"]["criteria"][0].update(check=[_script("./io_test")])), [{**OUT, **reader(i1(check=[_script("./alone")]))}], 2),
    "T1": (_plan(_lines), [{"remove_subtask_ids": ["core"], "update_subtasks": [TALLIES, *reader()["update_subtasks"]],
                            "remove_deps": [{"from": "lines", "to": "io"}], "add_deps": [seam("lines", "lines.c", "wc.c")]},
                           ROWS(TALLIES, "lines.c", "wc.c")], 3),
    "W1": (_plan(), [{**OUT, **anew("help", "help.txt", description="Writes the help text."), **reader()}], 3),
    "W2": (_plan(_lines), [{"remove_subtask_ids": ["core"], **reader()}, ROWS(_plan(_lines)["subtasks"][2], "lines.c")], 3)}
#: …whose first round leaves a criterion that read the gone part in no plan: nothing to report
UNSAID = {"B3", "F", "S2"}


@pytest.mark.parametrize("name", HISTORIES)
def test_every_round_reads_back_and_the_go_is_given_as_if_nothing_were_said(plans, name):
    plan, rounds, nodes = HISTORIES[name]
    text, said = filed(plan), []
    for fold in rounds:
        p, _, text = plans.refine(text, lambda row, c: [False], fold, "", finds={})
        said.append(reported(p))
        assert {c["depends_on"] for k in p["spec"]["subtasks"] for c in k["criteria"] if "depends_on" in c} <= {k["id"] for k in p["spec"]["subtasks"]}
        assert given(text) == (nodes if fold is rounds[-1] else given(text.replace(LINE, "")))
    assert said == [[LINE] if "core" in f.get("remove_subtask_ids", ()) and name not in {*UNSAID, "E"} else [] for f in rounds]


def _start(r, shared) -> dict:
    """Four parts, two of them reading another; `shared`: about half the criteria run one command more, the same."""
    plan = _plan()
    core, io = plan["subtasks"]
    plan["subtasks"] = [core, {**copy.deepcopy(core), "id": "text", "description": "Splits words.", "writes": ["text.c"],
                               "criteria": [{"name": "t1", "description": "splits", "depends_on": "core", "check": [_probe("./text_test")]}]},
                        io, {**copy.deepcopy(io), "id": "out", "description": "Prints.", "writes": ["out.c"], "runs": [],
                             "criteria": [{"name": "o1", "description": "prints", "depends_on": "text", "check": [_probe("./out_test")]}]}]
    plan["mappings"] = [{"criterion": "counts", "child_id": k["id"]} for k in plan["subtasks"]] + [{"criterion": "errors", "child_id": "io"}]
    plan["deps"] = [seam("core", to="text"), seam("core"), seam("text", "text.c", to="out")]
    for c in (c for k in plan["subtasks"] for c in k["criteria"] if shared and r.random() < .5):
        c["check"] = [*c["check"], MAKE]
    return plan


def _fold(r, plan, n) -> dict:
    """A round over `plan`: parts dropped, renamed, written anew or merged, seams given or not, a criterion of what is left changed."""
    parts = {k["id"]: k for k in copy.deepcopy(plan["subtasks"])}
    gone = r.sample(sorted(parts), min(len(parts) - 1, r.choice([0, 1, 1, 1, 2])))
    left, f = [k for k in parts if k not in gone], {"remove_subtask_ids": gone, "add_subtasks": [], "add_deps": [], "remove_subtask_criteria": []}
    again, to = {}, [{"criterion": c, "child_id": r.choice(left)} for c in ("counts", "errors")]
    for g in gone:
        how = r.choice(["drop", "rename", "anew", "another file", "merge", "back"])
        if how == "merge":
            o = parts[r.choice(left)]
            o["description"] += " " + parts[g]["description"]
            again[o["id"]] = o
        elif how != "drop":
            new = {**copy.deepcopy(parts[g]), "id": g if how == "back" else f"n{n}{g}", **({} if how == "rename" else {"description": f"Does work {n} {g}."}),
                   **({"writes": [f"{g}{n}.c"]} if how == "another file" else {})}
            for c in new["criteria"]:
                if r.random() < .5:
                    c.pop("depends_on", None)
            f["add_subtasks"].append(new)
            to.append({"criterion": r.choice(["counts", "errors"]), "child_id": new["id"]})
            f["add_deps"] += [seam(new["id"], *new["writes"], to=d["to"]) for d in plan["deps"] if d["from"] == g and d["to"] in left and r.random() < .7]
    if r.random() < .4:
        o = parts[r.choice(left)]
        c, change = r.choice(o["criteria"]), r.choice(["bare", "name", "check", "words"])
        if change == "bare":
            c.pop("depends_on", None)
        elif change == "name":
            f["remove_subtask_criteria"].append({"child_id": o["id"], "criterion": c["name"]})
            c["name"] += "x"
        else:
            c.update({"check": [_probe(f"./own{n}")]} if change == "check" else {"description": c["description"] + " more"})
        again[o["id"]] = o
    return {**f, "update_subtasks": list(again.values()), "add_mappings": to}


def wander(plans, seed, shared, rounds=3):
    """The file after each round of the history `seed`."""
    r, text = random.Random(seed), filed(_start(random.Random(seed), shared))
    for n in range(rounds):
        fold = _fold(r, planning.artifact.parse(text)["spec"], n)
        p, _, text = plans.refine(text, lambda row, c: [False], fold, "", finds={})
        yield fold, p, text


@pytest.mark.parametrize("shared", [False, True], ids=["", "one command in many checks"])
def test_no_history_leaves_a_file_that_does_not_read_or_a_line_that_holds(plans, shared):
    lines = 0
    for seed in range(20):
        for _, p, text in wander(plans, seed, shared):
            ids, said = {k["id"] for k in p["spec"]["subtasks"]}, reported(p)
            assert {c["depends_on"] for k in p["spec"]["subtasks"] for c in k["criteria"] if "depends_on" in c} <= ids, seed
            assert bool(given(text)) is not bool(TL._decompose.go_refusals(p["spec"], p["goal"])), seed
            lines += len(said)
    assert lines, "the case itself"
