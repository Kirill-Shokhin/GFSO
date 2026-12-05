"""What a handover keeps holds past the cases its pinned checks build (E4: a correction rides on its criterion, the
first contract is kept, a change names its criterion): a read-modify-write that echoes the served words, the first
contract's own words after a correction, and a delivery's changes read off its record with no store standing."""
import dataclasses
import threading

import gfso.past as PA
import gfso.store as S
import gfso.tools_llm as TL
import gfso.validate as VAL
from gfso import tools as T
from gfso.core.types import AgentId, TaskId
from tests import test_a_change_names_the_criterion_it_serves as CS
from tests import test_a_nodes_first_contract_is_kept as FC
from tests import test_a_persons_correction_rides_on_its_criterion as PC
from tests.support import REGISTER, criterion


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
    e.record_root_issuer(TaskId("root"), AgentId("me"))
    T.create_task(e, "root", {"description": FC.FIRST[0], "accepted_risks": REGISTER,
                              "criteria": [criterion("g", FC.FIRST[1], asked="his first words")]}, assignee="w")
    e.wait_idle()
    out = TL.TOOLS["revise"](e, "root", {"description": FC.FIRST[0], "accepted_risks": REGISTER,
                                         "criteria": [criterion("g", "G restated")]}, agent="me",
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
    serves = {c["commit"]: c.get("serves") for c in TL.TOOLS["get_task"](e, "root")["changes"]}
    assert serves == {named: "f", bare: None, stray: None}, serves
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
    serves = {c["commit"]: c.get("serves") for c in TL.TOOLS["get_task"](e, "root")["changes"]}
    assert serves == {named: "f", bare: None, stray: None}, serves
    steps = [s for s in TL.next_steps(e, actor="user")["steps"] if s["task_id"] == "root"]
    assert any(bare[:12] in " ".join(s.get("outside_the_contract", [])) for s in steps), steps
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
    assert "changes_unread" in TL.TOOLS["get_task"](e, "root"), "the range was read despite its failure"
    monkeypatch.setattr(S, "range_in", real)
    assert "tidy the helpers" in VAL._change(e, e.graph.get_task(TaskId("root")), stray, None)
    serves = {c["commit"]: c.get("serves") for c in TL.TOOLS["get_task"](e, "root")["changes"]}
    assert serves == {named: "f", bare: None, stray: None}, serves
    e.stop()


def test_a_moved_start_reads_unread_at_once_then_its_range_from_the_new_start(tmp_path):
    """Where a node's start moves after its delivery (`past.moved_start`), the range recorded from the old start is no
    answer: a read says unread at once, and its validation reads the range from the new one."""
    e, _, named, bare, stray = CS._delivered(tmp_path)
    S._kept_first(e, stray)                   # …its keep done: what records the range from the new start is no keep
    PA.moved_start(e, "root", PA.start_of(e, "root"), named, "parts joined before its work")
    assert PA.start_of(e, "root") == named
    assert "changes_unread" in TL.TOOLS["get_task"](e, "root")
    S.held(e, None, stray)
    VAL._change(e, e.graph.get_task(TaskId("root")), stray, None)
    serves = {c["commit"]: c.get("serves") for c in TL.TOOLS["get_task"](e, "root")["changes"]}
    assert serves == {bare: None, stray: None}, serves
    e.stop()


def test_the_changes_read_are_the_delivered_commits_while_a_check_before_a_delivery_judges_another(tmp_path):
    """While a check of a committed tree before a delivery runs (`judging_before_delivery`), the node's changes are its
    last DELIVER's under the version that stands, never that tree's. RED while `changes_of` read `delivered()`."""
    e, _, named, bare, stray = CS._delivered(tmp_path)
    with e.judging_before_delivery("root", "tree", named):
        serves = {c["commit"]: c.get("serves") for c in TL.TOOLS["get_task"](e, "root")["changes"]}
    assert serves == {named: "f", bare: None, stray: None}, serves
    e.stop()
