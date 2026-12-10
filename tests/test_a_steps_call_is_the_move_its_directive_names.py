"""A step carries the move its directive names as data (`call`), chosen where the directive is, and the agents' door
says that call — never a move guessed from the step's action alone.

Measured on the development graph (12-10): the door named a step's move by its action through a table of its own, so
eight of engineering's twelve `DELIVER`s were taken wholes whose PART was the holder's to ACCEPT — a critic sent one and
the engine accepted the DELIVER of a whole with eight parts unfinished —, a delivery whose verdict on record is FAIL was
named `PASS`, and an observation with its ⊥ recorded was named `PASS`. So: each kind of directive the frontier says, its
call the move it names — a taken whole's the ACCEPT of its part, a recorded FAIL the FAIL — over graphs that produce
each kind; a DELIVER of a whole with parts unfinished is named nowhere; a directive of a kind no row names is red.

CONTROL: the call of `_carry_on` set back to the whole's DELIVER, or the recorded verdict's to PASS — red."""
from __future__ import annotations

import re

import pytest

import gfso.mcp.server as S
from gfso import tools as T
from gfso.core.types import TaskId
from gfso.engine.frontier import NodeSteps as FS
from gfso.mcp import text as X
from gfso.runtime import ProjectRegistry
from tests.test_a_taken_whole_with_no_part_in_work_owes_its_holder import _taken_whole
from tests.test_an_undecided_validation_ends_with_an_owner import _persons
from tests.engines import _engine
from tests.test_a_seam_he_issues_is_checked_by_the_validator import _solo_root_delivered
from tests.test_the_answers_keep_their_regulation import ME, _doc_graph

#: every kind of directive the frontier says, by its head, and the moves its call may be: a set of signals or verbs,
#: `wait` where it names none of its reader's — the head read past what a door says over it (`HELD_BY_MODE`, …)
KINDS = [
    ("carry on", r"^CARRY ON '", {"ACCEPT", "ASSIGN"}),
    ("execute", r"^EXECUTE leaf '", {"DELIVER"}),
    ("fix", r"^(FIX AND )?RE-DELIVER '", {"DELIVER"}),
    ("aggregate", r"^AGGREGATE '", {"DELIVER"}),
    ("take", r"^(TAKE|RE-ACCEPT) '|^TAKE it when|^ACCEPT it \(consent", {"ACCEPT"}),
    ("not yours", r"^NOT YOURS — \S+'s to take", {"ACCEPT"}),
    ("sign fail", r"^SIGN (THE VERDICT on '[^']+' \([^)]*\)[^.]*? — FAIL\b|NO PASS on ')", {"FAIL"}),
    ("sign", r"^SIGN THE VERDICT on '", {"PASS"}),
    ("validate", r"^VALIDATE '", {"PASS|FAIL", "validate_result", "record_verdict"}),
    ("observe", r"^OBSERVE THIS DELIVERY of '[^']+' \(", {"validate_result", "record_verdict", "revise",
                                                           "edit_criteria", "set_checker", "CANCEL"}),
    ("checker's wait", r"^OBSERVE THIS DELIVERY of '[^']+' waits on|^OBSERVED BY ITSELF|^PERFORMED BY|^WAITING —",
     {"wait"}),
    ("checker", r"^CHECK '", {"record_verdict"}),
    ("repair", r"^REPAIR THE PLAN of '|^ITS SPLIT IS OWED", {"decompose", "auto_decompose"}),
    ("check plan", r"^CHECK THE PLAN of '", {"review_decomposition"}),
    ("close gaps", r"^CLOSE THE PLAN GAPS of '", {"dispute_finding"}),
    ("held unread", r"IS HELD until its review is answered, nothing of it issued: no review has read it",
     {"review_decomposition"}),
    ("held findings", r"IS HELD until its review is answered, nothing of it issued: unanswered", {"dispute_finding"}),
    ("held answered", r"IS (HELD until its review is answered|WRITTEN AND KEPT), nothing of it issued: every finding",
     {"auto_decompose"}),
    # …refused while a producer it names stands open: then the producer's own move, the block's issuer's (`by_producers`)
    ("blocked", r"^'[^']+' \([^)]*\) is BLOCKED", {"RESOLVE_BLOCK", "ACCEPT", "DELIVER", "PASS|FAIL", "FAIL", "PASS",
                                                     "wait"}),
    ("challenged", r"^'[^']+' \([^)]*\) is CHALLENGED", {"ACCEPT_CHALLENGE|REJECT_CHALLENGE", "wait"}),
    ("confirm", r"^CONFIRM cancellation of '", {"CONFIRM_CANCEL"}),
    ("decide", r"^DECIDE on '", {"revise", "record_verdict", "edit_criteria", "set_checker", "CANCEL"}),
    ("stopped", r"^ITS EXECUTOR (STOPPED|CANNOT GO ON)", {"revise", "reassign", "CANCEL", "wait"}),
    ("recover", r"^RECOVER UNDER '", {"reopen"}),
    ("unsettled", r"^NOTHING IS SETTLED on '", {"reassign"}),
]
#: what a door writes over the directive it hands on (`tools._mark_mine`) — read past it to the frontier's own head
OVER = re.compile(r"^(NOT YOURS|ACCEPT it \(consent is yours\)|PERFORMED BY)[^|]*(\|[^|]*)*?\| contract(?: was)?: ")
#: the kinds each graph below must produce, the two the door misnamed first among them
MET = {"carry on", "execute", "take", "sign fail", "sign", "validate", "observe", "held findings", "held answered",
       "blocked", "challenged", "confirm", "decide"}


def kind(s: dict) -> tuple[str, set]:
    """The row of `KINDS` a step's directive is said by."""
    d = str(s["directive"])
    head = OVER.sub("", d, count=1)
    rows = [(k, moves) for k, rx, moves in KINDS if re.search(rx, head) or re.search(rx, d)]
    assert rows, f"a directive no row of KINDS names: {d[:300]}"
    return rows[0]


def the_move(e, s: dict) -> str:
    """What is wrong with step `s`'s call against its directive; "" where it is the move named."""
    k, moves = kind(s)
    if X.move_of(s) not in moves:
        return f"{k}: {X.move_of(s)} not in {moves}"
    target = X.on(s)
    if k == "blocked" and (bool(open_ := FS(e).open_blockers(e.graph.get_task(TaskId(s["task_id"]))))
                           != (X.move_of(s) != "RESOLVE_BLOCK")
                           or open_ and X.move_of(s) != "wait" and target not in open_):
        return f"blocked on {open_ or 'nothing open'}: its call {X.move_of(s)} on {target}"
    if k == "challenged" and X.move_of(s) != "wait" and not {"new_spec", "justification"} <= set(s["call"]):
        return f"challenged: its call closes the dispute empty: {s['call']}"
    if k == "carry on" and str(getattr(e.graph.get_parent(TaskId(target)), "id", "")) != s["task_id"]:
        return f"carry on: its call is on {target}, no part of {s['task_id']}"
    if X.move_of(s) == "DELIVER" and (open_ := [str(c.id) for c in e.graph.get_active_children(TaskId(target))
                                                 if not e.joins.landed(c)]):
        return f"a DELIVER of {target} named over its parts unfinished: {open_}"
    return ""


def kinds_and_wrong(e, readers, steps=None) -> tuple[set, list]:
    """The kinds `readers`' steps are said by — `steps` as a frontier stood, else as it stands — and what is wrong."""
    met, wrong = set(), []
    for me in readers:
        for s in (steps or {}).get(me) or T.next_steps(e, None, me)["steps"]:
            met.add(kind(s)[0])
            if why := the_move(e, s):
                wrong.append((me, s["task_id"], why, str(s["directive"])[:200]))
    return met, wrong


@pytest.fixture(scope="module")
def doc(tmp_path_factory):
    """The document's graph, as its cases leave it."""
    mp = pytest.MonkeyPatch()
    mp.setenv("GFSO_L2_GATE", "1")
    mp.setenv("GFSO_DATA_DIR", str(tmp_path_factory.mktemp("calls")))
    mp.setattr(S, "_principal_of", S._principal_of)
    reg = ProjectRegistry(default_storage="memory", default_llm="stub", seed=False)
    d = _doc_graph(reg)       # …its last cases a block of op.pg_n2 and a challenge of op.pg_n7
    e = d.e
    e.said, e.steps = d.said, d.steps
    yield e
    for x in list(reg._engines.values()):
        x.stop()
    mp.undo()


def test_each_kind_of_step_names_the_move_its_directive_names(doc, tmp_path, monkeypatch):
    met, wrong = kinds_and_wrong(doc, (ME, "engineering"), doc.steps)
    m, w = kinds_and_wrong(doc, (ME, "engineering"))          # …and as its last cases left it
    met, wrong = met | m, wrong + w
    monkeypatch.setenv("GFSO_L2_GATE", "0")    # …the graphs below are their own tests', made as those make them
    for lapse in (False, True):          # …an observation with its ⊥ recorded, and its lapse to the issuer
        d = tmp_path / str(lapse)
        d.mkdir()
        e, _ = _persons("solo", d, lapse=lapse)
        m, w = kinds_and_wrong(e, (ME, "user"))
        met, wrong = met | m, wrong + w
        e.stop()
    e = _solo_root_delivered()          # …his seam to his agent in its chat, delivered: its observation owed
    m, w = kinds_and_wrong(e, (ME, "user"))
    met, wrong = met | m, wrong + w
    e.stop()
    e = _engine()                       # …a taken whole, its parts offered to its holder
    _taken_whole(e, "stream-1", "stream-1", "stream-1")
    for kid in ("c0", "c1"):            # …beside them a delivery its issuer signs on a verdict recorded
        T.signal(e, kid, "ACCEPT", "stream-1")
        T.signal(e, kid, "DELIVER", "stream-1", result="built")
    T.TOOLS["record_verdict"](e, "c1", "PASS", reviewer="stream-1", observed={"k1": "ran `check k1`: it holds"})
    m, w = kinds_and_wrong(e, ("stream-1",))
    met, wrong = met | m, wrong + w
    e.stop()
    assert not wrong, "\n".join(map(str, wrong))
    assert MET <= met, f"kinds no graph here produced: {MET - met}"


def test_a_taken_whole_is_carried_on_by_its_parts_accept_and_a_recorded_fail_is_failed(doc):
    """The two the door misnamed, as the door said the document's frontier: the whole `op` is no DELIVER of anyone's,
    its offered part's ACCEPT is; the recorded FAIL on `op.pg_n5` is a FAIL, never a PASS."""
    said = doc.said["frontier"]
    assert not re.search(r"^DELIVER \d+: .*(?<![\w.])\.(?![\w.])", said, re.M), said
    assert "\nACCEPT 1: pg_n7\n" in said and "\nFAIL 1: pg_n5 · user's, the person's" in said and "PASS 2" not in said, said
