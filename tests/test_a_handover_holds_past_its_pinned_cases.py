"""What a handover keeps holds past the cases its pinned checks build (E4: a correction rides on its criterion, the
first contract is kept, a change names its criterion): a read-modify-write that echoes the served words, the first
contract's own words after a correction, and what a delivery's executor names read off its record, no store
standing."""
import dataclasses
import sqlite3
import threading
from contextlib import closing
from importlib.resources import files
from pathlib import Path

import gfso.past as PA
import gfso.store as S
import gfso.tools_llm as TL
import gfso.validate as VAL
from gfso import tools as T
from gfso.core.types import AgentId, Criteria, Signal, SignalData, Spec, TaskId
from gfso.delegate import Dispatcher
from gfso.reports import tools_of
from gfso.sessions import run_executor
from gfso.validate import auto_validate
from tests import test_a_change_names_the_criterion_it_serves as CS
from tests import test_a_nodes_first_contract_is_kept as FC
from tests import test_a_persons_correction_rides_on_its_criterion as PC
from tests import test_audit_persistence as AP
from tests.support import REGISTER, criterion, pinned
from tests import test_a_node_works_in_its_own_place as NP
from tests.test_the_validator_reads_what_the_delivery_changed import _Hears


def _said(e, tid="root") -> dict:
    """What the delivery's executor says it serves, as `get_task` serves it."""
    return TL.TOOLS["get_task"](e, tid)["serves"]


def _commits(e, tid="root") -> list:
    """The commits of its delivery whose own trailer names a criterion of its contract."""
    return [c["commit"] for c in _said(e, tid).get("commits", ())]


def test_a_correction_sent_back_with_the_words_it_read_records_the_new_ones():
    """A read-modify-write echoes each criterion as `get_task` served it, its `asked` with it: the words it read are no
    words of the caller's, and the person's new words replace them on the criterion the revision changes. RED while
    an echoed `asked` kept the old words over his correction (critic over 6acdb45a)."""
    e = PC._a_part()
    PC._correct(e, "first words", a1="A1 v2")
    served = TL.TOOLS["get_task"](e, "root.a")["criteria"]
    out = TL.TOOLS["edit_criteria"](e, "root.a", [PC._crit(c["name"], "A1 v3" if c["name"] == "a1" else c["description"],
                                                        **({"asked": c["asked"]} if c.get("asked") else {}))
                                                  for c in served], agent="me", user_said="second words")
    e.wait_idle()
    assert not (out or {}).get("refused"), out
    assert PC._asked(e) == {"a1": "second words", "a2": None}, PC._asked(e)
    e.stop()


def test_the_words_it_was_first_issued_on_stay_with_it_after_a_correction(tmp_path):
    """The log's version carries each criterion's `asked`: a later correction on the person's words replaces the
    criterion's words now, never those its first contract stated. RED while a logged version dropped `asked`."""
    e = FC._engine(tmp_path / "g.db")
    e.record_root_issuer(TaskId("root"), AgentId("user"))
    T.create_task(e, "root", {"description": FC.FIRST[0], "accepted_risks": REGISTER,
                              "criteria": [criterion("g", FC.FIRST[1], asked="his first words")]}, assignee="w")
    e.wait_idle()
    out = TL.TOOLS["revise"](e, "root", {"description": FC.FIRST[0], "accepted_risks": REGISTER,
                                         "criteria": [criterion("g", "G restated")]}, agent="user",
                             user_said="his later words")
    e.wait_idle()
    assert not (out or {}).get("refused"), out
    assert [c.get("asked") for c in FC._first(e)["criteria"]] == ["his first words"], FC._first(e)
    assert [c.get("asked") for c in TL.TOOLS["get_task"](e, "root")["criteria"]] == ["his later words"]
    e.stop()


def test_what_each_change_serves_is_read_off_the_delivery_record_not_a_store_as_it_stands(tmp_path, monkeypatch):
    """A read of a delivery's changes (get_task, the issuer's step) reads what its keep recorded, never git: it starts
    no project container and reads the same after a restart. RED while a read reached the project's store — here
    closed to every call after the keep, as a stopped container's store is to a read."""
    e, _, named, bare, stray = CS._delivered(tmp_path)
    S._kept_first(e, stray)

    def _closed(*a, **k):
        raise AssertionError("a read reached the project's store")
    monkeypatch.setattr(S, "_where", _closed)
    assert _commits(e) == [named], _commits(e)
    e.stop()


def test_a_criterion_with_fields_no_door_serves_read_back_and_sent_unchanged_takes_no_words():
    """A criterion stored with `input`/`expected` (fields `get_task` does not serve, nor a door take) comes back from a
    read-modify-write without them: that is no change of the person's, and his words land only on the criterion the
    revision does change. RED while «changed» compared every field of the criterion."""
    e = PC._a_part()
    t = e.graph.get_task(TaskId("root.a"))
    old = dataclasses.replace(t.spec, criteria=tuple(dataclasses.replace(c, input="in", expected="out")
                                                     if c.name == "a1" else c for c in t.spec.criteria))
    e.revise(TaskId("root.a"), old, AgentId("me"))
    e.wait_idle()
    PC._correct(e, "his words on A2", a2="A2 restated")
    assert PC._asked(e) == {"a1": None, "a2": "his words on A2"}, PC._asked(e)
    e.stop()


def test_the_range_comes_with_the_delivery_and_no_read_waits_for_a_keep(tmp_path, monkeypatch):
    """The delivering side reads its commits where the work is, before its DELIVER is sent (`past.range_at_delivery`),
    and the DELIVER carries them: with its keep held up for good, get_task and the issuer's step read them at once.
    RED while a read waited for the keep, or only the keep recorded them."""
    hold = threading.Event()
    monkeypatch.setattr(S, "keep", lambda *a, **k: threading.Thread(target=hold.wait, daemon=True).start())
    e, _, named, bare, stray = CS._delivered(tmp_path)
    assert _commits(e) == [named], _commits(e)
    steps = [s for s in TL.next_steps(e, actor="user")["steps"] if s["task_id"] == "root"]
    assert any(named[:12] in s.get("serves", "") for s in steps), steps
    hold.set()
    e.stop()


def test_a_range_its_delivery_did_not_read_is_read_by_its_validation(tmp_path, monkeypatch):
    """A delivery whose commits were not read where the work is, nor by its keep, says so at once, and its validation
    (`validate._change`) reads them in the project's store — a delivery from before this record reads the same way.
    RED while a reader waited, or the validation read nothing more."""
    real = S.range_in

    def _fails(*a):
        raise OSError("git log refused")
    monkeypatch.setattr(S, "range_in", _fails)
    e, _, named, bare, stray = CS._delivered(tmp_path)
    S._kept_first(e, stray)
    assert "commits_unread" in _said(e), "the range was read despite its failure"
    monkeypatch.setattr(S, "range_in", real)
    assert "write f" in VAL._change(e, e.graph.get_task(TaskId("root")), stray, None)
    assert _commits(e) == [named], _commits(e)
    e.stop()


def test_a_moved_start_reads_unread_at_once_then_its_range_from_the_new_start(tmp_path):
    """Where a node's start moves after its delivery (`past.moved_start`), the range recorded from the old start is no
    answer: a read says unread at once, and its validation reads the range from the new one."""
    e, _, named, bare, stray = CS._delivered(tmp_path)
    S._kept_first(e, stray)                   # …its keep done: what records the range from the new start is no keep
    PA.moved_start(e, "root", PA.start_of(e, "root"), named, "parts joined before its work")
    assert PA.start_of(e, "root") == named
    assert "commits_unread" in _said(e), _said(e)
    S.held(e, None, stray)
    VAL._change(e, e.graph.get_task(TaskId("root")), stray, None)
    assert _commits(e) == [] and "commits_unread" not in _said(e), _said(e)
    e.stop()


def test_the_changes_read_are_the_delivered_commits_while_a_check_before_a_delivery_validates_another(tmp_path):
    """While a check of a committed tree before a delivery runs (`validating_before_delivery`), the node's changes are its
    last DELIVER's under the version that stands, never that tree's. RED while the reader read `delivered()`."""
    e, _, named, bare, stray = CS._delivered(tmp_path)
    with e.validating_before_delivery("root", "tree", named):
        assert _commits(e) == [named], _commits(e)
    e.stop()


class _Names(NP._Executor):
    """A session the system runs that names, at its DELIVER, the criteria its change serves (`named`; None: names none)
    and commits nothing itself: the system commits its place."""

    def __init__(self, tid, files, named):
        super().__init__(tid, files)
        self.named = named
        self.cwd = self.packet = None          # …where it ran and the packet it was handed, once it runs
        self.answers: list = []

    def run_agent(self, system, user, allowed_tools, cwd=None, timeout=None):
        self.cwd, self.packet = cwd, user
        self.calls.append({"duration_ms": 1, "output_tokens": 1})
        for name, text in self.files.items():
            (Path(cwd) / name).write_text(text)
        self.answers = [self.serves("signal", {"signal": "DELIVER", "result": f"{self.tid}: written",
                                               "self_validation": "PASS",
                                               **({"serves": self.named} if self.named is not None else {})})]
        self.serves.over()
        self.serves.checked = True
        return "done"




def test_an_auto_delivery_shows_what_its_executor_named_and_accuses_no_commit(tmp_path):
    """auto's wiring (the dispatcher's ACCEPT, the system's commit of the place, its validation): a session is asked at
    its DELIVER which criteria its change serves, and its issuer and its validator are shown what it named — one that
    named nothing reads «not named»; no commit is listed as serving nothing, the system's own included. RED while no
    door asked an executor and every system commit read «serves none» (critic over 488ceeec)."""
    said = tools_of({"delivered": "DELIVER"})[0]
    assert "serves" in said["inputSchema"]["properties"] and "`serves`" in said["description"], said
    assert all("`serves`" in (files("gfso.mcp") / "prompts" / f).read_text(encoding="utf-8")
               for f in ("executor.md", "executor_scope.md")), "an executor's instructions do not ask"
    e, agents, _ = NP._plan(tmp_path, whole="exec-1")
    sessions, validated = {"a": _Names("a", {"a.c": "A\n"}, ["a_ok"]), "b": _Names("b", {"b.c": "B\n"}, None)}, {}
    d = Dispatcher(e, agents, poll=30,
                   runner=lambda en, t, ex, ag: run_executor(en, t, ex, ag, _llm=sessions[str(t)]),
                   validator_runner=lambda en, t, ag, **k: auto_validate(en, t, ag, _llm=validated.setdefault(str(t),
                                                                                                         _Hears()), **k))
    NP._drive(e, d, lambda: all(validated.get(t) and validated[t].packets for t in "ab"))
    assert (_said(e, "a")["serves"], _said(e, "b")["serves"]) == (["a_ok"], None)
    assert "the executor says it serves: a_ok" in validated["a"].packets[0], validated["a"].packets[0]
    assert "not named" in validated["b"].packets[0].split("What the executor says this delivery serves")[1].split("##")[0]
    assert not any("serve no criterion" in validated[t].packets[0] for t in "ab")
    issuer = str(e.graph.issuer_of(TaskId("a")))
    assert not any(k.startswith("outside_the_contract") for s in TL.next_steps(e, actor=issuer)["steps"] for k in s)
    e.stop()


def test_a_deliver_leaving_serves_out_reads_not_named_and_an_empty_one_named_none(tmp_path):
    """An omitted `serves` is undecided — «not named» —, an explicit `[]` is the executor's word that its change serves
    no criterion, shown as such; neither is a drift listing. RED while an omitted field read as «asked, named none»."""
    for named, shown in (({}, "the executor does not say what it serves (not named)"),
                         ({"serves": []}, "the executor says it serves: none (named none)")):
        (where := tmp_path / str(bool(named))).mkdir()
        e, *_ = CS._delivered(where, **named)
        assert _said(e)["serves"] == named.get("serves"), _said(e)
        steps = [s for s in TL.next_steps(e, actor="user")["steps"] if s["task_id"] == "root"]
        assert any(s.get("serves", "").startswith(shown) for s in steps), steps
        e.stop()


def test_a_deliver_row_from_before_serves_reads_not_named_after_a_restart(tmp_path):
    """The sqlite log keeps what a DELIVER said across a restart — `[]` as named none —, and a database written before
    the column gains it on opening, its DELIVER rows read None: not named."""
    db = tmp_path / "t.db"
    e = AP._mk(db)
    e.assign_task(TaskId("n"), Spec("work", (Criteria("c", "C", check=pinned("c")),)), AgentId("human"))
    e.send_signal_sync(SignalData(signal=Signal.ACCEPT, task_id=TaskId("n"), source=AgentId("human")))
    e.send_signal_sync(SignalData(signal=Signal.DELIVER, task_id=TaskId("n"), source=AgentId("human"), result="r",
                                  serves=()))
    e.stop()
    assert _delivered_serves(db) == [()]
    with closing(sqlite3.connect(db)) as c, c:            # …as a database from before the column holds it
        c.execute("ALTER TABLE audit_log DROP COLUMN delivered_serves")
    assert _delivered_serves(db) == [None]


def _delivered_serves(db) -> list:
    """What each DELIVER of node `n` said it serves, read by an engine opened on `db` afresh."""
    e = AP._mk(db)
    try:
        return [x.serves for x in e.audit_log(TaskId("n")) if x.signal == Signal.DELIVER]
    finally:
        e.stop()
