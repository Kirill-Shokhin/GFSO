"""While a performed node waits on a limit or on its place, its read and its step say the cause, since when it waits, when
it is tried again and what its issuer may do meanwhile — the project not stopped, nothing else says it.

CONTROLS: `frontier.retry_said` answering None → every case; `since` restamped at each refusal
(`Parking.wait_for_retry`) → the second test; the wait kept past its next try → the last."""
from __future__ import annotations

from datetime import datetime

import pytest

import gfso.engine.parking as P
from gfso.core.graph.model import generation_of_task
from gfso.core.types import PlaceUnavailable, TaskId
from gfso.mcp.text import answer_text
from tests.chat_held_project import DOWN, EXEC, M, N, TROUBLES, held, stand, step  # noqa: F401
from tests.two_machines import store, two_repositories, world  # noqa: F401

CAUSES = {"the account's limit": "usage limit", "the account refused": "token was refused",
          "its place down at the start": DOWN, "its place dead at the move": DOWN, "its place dead under the call": DOWN}


def _at(t: float) -> str:
    return f"{datetime.fromtimestamp(t):%Y-%m-%d %H:%M}"


def _waits(w, tid=N) -> dict:
    return w.e.parking.retry_of(w.e.graph.get_task(TaskId(tid)))


@pytest.mark.parametrize("trouble", CAUSES)
def test_its_read_and_its_step_say_why_since_when_until_when_and_whose_move(held, trouble):  # noqa: F811
    w = held()
    TROUBLES[trouble](w)
    read, s = w.door("get_task", N), step(w, N)
    assert CAUSES[trouble] in str(read.get("waits_for_retry")) and CAUSES[trouble] in s["directive"], (read, s)
    for said in (str(read.get("waits_for_retry")), s["directive"], answer_text("get_task", read)):
        for part in (CAUSES[trouble], f"waits since {_at(_waits(w)['since'])}", f"again by itself at {_at(_waits(w)['at'])}",
                     f"`reassign(task_id={N}", f"`signal(task_id={N}, signal=CANCEL)`", 'perform="chat"'):
            assert part in said, (part, said)
    assert s["directive"].startswith("WAITS") and s["waits_for_retry"] == read["waits_for_retry"]
    assert "waits_for_retry" not in w.door("get_task", M), "another node's wait"


def test_it_waits_since_its_first_refusal_and_no_longer_once_tried_or_handed_on(held, monkeypatch):  # noqa: F811
    w = held()
    TROUBLES["its place down at the start"](w)
    assert "waits_for_retry" in w.door("get_task", N)
    first, now = _waits(w), P.time.time()
    monkeypatch.setattr(P.time, "time", lambda: now + 3600)
    assert "waits_for_retry" not in w.door("get_task", N), "its next try came"
    w.d._seen.clear()                                # …its timer, fired
    w.rounds(N)
    assert _waits(w)["since"] == first["since"] and _waits(w)["at"] > first["at"]
    w.ok("reassign", N, "user")
    assert "waits_for_retry" not in w.door("get_task", N), "a wait of a version no longer in force"


def test_under_a_stop_it_is_not_tried_again_by_itself(held):  # noqa: F811
    """CONTROL: the stop not asked (`frontier.retry_said`)."""
    w = held()
    TROUBLES["the account's limit"](w)
    w.e.stops.pause("user", "lunch")
    for said in (w.door("get_task", N)["waits_for_retry"], step(w, N)["directive"]):
        assert "again by itself" not in said and "goes on once that is started (`start_project`)" in said, said
    w.e.stops.resume("user")
    assert "again by itself at" in w.door("get_task", N)["waits_for_retry"]


def test_a_delivery_whose_validator_waits_names_the_moves_its_issuer_has(held):  # noqa: F811
    """Its validator chosen, his PASS waits for its record: each move named lands, and PASS is not among them."""
    w = held()
    w.rounds(N)
    w.ok("set_checker", N, "validator")
    w.mp.setattr(w.d, "_validate", lambda *a, **k: (_ for _ in ()).throw(PlaceUnavailable("default", DOWN)))
    w.d._validate_guarded(TaskId(N), generation_of_task(w.e.graph.get_task(TaskId(N))))
    said = w.door("get_task", N)["waits_for_retry"]
    assert DOWN in said and "PASS" not in said and "stand meanwhile" not in said, said
    for named in (f"`signal(task_id={N}, signal=FAIL, failed_criteria=", f"`reassign(task_id={N}", "signal=CANCEL"):
        assert named in said, said
    assert not w.door("signal", N, "PASS", "user", confirm=True).get("accepted")
    w.ok("signal", N, "FAIL", "user", failed_criteria=["k"], reason="seen by hand")


def test_the_issuers_move_it_names_takes_the_node_to_his_chat(held):  # noqa: F811
    w = held()
    TROUBLES["the account's limit"](w)
    w.ok("reassign", N, "user")
    w.accept(N, perform="chat")
    w.deliver(N)
    assert w.began == [N]
