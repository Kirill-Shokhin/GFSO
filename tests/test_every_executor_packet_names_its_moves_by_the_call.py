"""Every executor packet — the first round's, a rework's, a scope's, a continued round's — says one thing of the moves: they
are made by calling `signal` (DELIVER, BLOCK, CHALLENGE), and nothing written is read as one (`sessions.BY_CALL`). A packet
that told the model to report a status word in its text asked for a move its text no longer makes.

CONTROL: put back any «report `status: "challenge"`» or «`blocked`» line in `packets` → red."""
from __future__ import annotations

import inspect
import re

import gfso.packets as P
import gfso.sessions as S
from gfso.core.types import TaskId
from tests.cli_stand import project
from tests.test_an_unchanged_redelivery_is_no_new_round import _fail_over, _leaf, _leaves

#: a move asked for as a word in the text
WRITTEN = re.compile(r'status: \\?"|`blocked`|`challenge`|report `|Report `')


def _said(packet: str) -> list:
    return WRITTEN.findall(packet)


def test_the_first_rounds_packet_names_both_moves_by_the_call(tmp_path):
    e, _, _ = project(tmp_path)
    packet = P.executor_packet(e, e.graph.get_task(TaskId("root")), None) + S.BY_CALL
    e.stop()
    assert not _said(packet), _said(packet)
    assert "call `signal` with challenge" in packet.lower() and "call `signal` with block" in packet.lower()
    assert "Nothing you write is read as your move" in packet


def test_a_rework_packet_on_criteria_that_fail_every_round_names_them_by_the_call(tmp_path, monkeypatch):
    e, _, _ = _leaves(tmp_path, monkeypatch)
    for tree in ("tree-1", "tree-2", "tree-3"):
        _fail_over(e, "root.a", "a_ok", tree)
    packet = P.executor_packet(e, _leaf(e), None)
    e.stop()
    assert "REWORKING" in packet and "failed in each of the last 3 rounds" in packet, packet
    assert not _said(packet), _said(packet)
    assert packet.lower().count("call `signal` with challenge") >= 3, packet


def test_no_text_of_the_packets_asks_for_a_written_move():
    assert not _said(inspect.getsource(P)), _said(inspect.getsource(P))
