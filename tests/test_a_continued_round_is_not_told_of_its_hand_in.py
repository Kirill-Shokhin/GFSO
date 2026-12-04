"""Whether a DELIVER was handed in is its own call's answer, read in its turn, and nothing else tells the executor so: a
round continued past a bound of the system's (its turn cap, `--resume`) gets a packet with no word of the refused hand-in,
and no rework packet says a re-handed tree was refused. The refusal stays on the record for its issuer; the validation's
word on a delivery (how it built it) is a verdict, not an answer, and is still said. The author: «любой исполнитель должен
сам уметь понимать сдал он в систему или нет. Вместо этого ты хочешь открыть второй канал от диспетчера который будет ему
в этом подсказывать».

CONTROLS: give `_HEADS` its HELD heading back, or `_rework_section` a line on `Engine.rehanded` → the line is found; scan
HELD among `_last_delivery_text`'s prefixes → the build is no longer said after a refused hand-in."""
from __future__ import annotations

import gfso.delegate as D
import gfso.packets as P
import gfso.sessions as S
from gfso.adapters import worktrees as W
from gfso.core.types import Signal, TaskId
from tests.cli_stand import DELIVER, moves, project, stand  # noqa: F401 — a fixture
from tests.test_an_unchanged_redelivery_is_no_new_round import _fail_over, _leaf, _leaves, _refused

ROOT = TaskId("root")
#: what the dispatcher's second channel said, in any of its words
TOLD = ("NOT handed in", "lift this before you deliver", "merge left unfinished", "handed in the very files",
        "was refused")


def test_a_round_continued_past_its_turn_cap_is_not_told_its_hand_in_was_refused(tmp_path, stand, monkeypatch):
    llm, started, state = stand
    e, agents, _ = project(tmp_path)
    monkeypatch.setattr(W, "merging", lambda *a, **k: True)

    def refused(cli):
        out = yield from cli.call(DELIVER)
        assert "merge left unfinished" in out["error"], out
        yield from cli.result("", subtype="error_max_turns", terminal_reason="max_turns")

    def continued(cli):
        yield from cli.result("still working")
    state["script"] = [refused, continued]
    assert S.run_executor(e, ROOT, "exec-1", agents, _llm=llm)["bound"] == "max_turns"
    assert any("delivery held" in str(r.get("message")) and "merge left unfinished" in str(r.get("message"))
               for r in e.pipeline_log()), "the refusal is on the record, for its issuer"
    S.run_executor(e, ROOT, "exec-1", agents, _llm=llm)
    assert len(started) == 2 and "--resume" in started[1].argv
    assert not [w for w in TOLD if w in started[1].prompt], started[1].prompt
    assert not moves(e)
    e.stop()


def test_the_rework_after_a_refused_re_hand_says_nothing_of_it(tmp_path, monkeypatch):
    e, _, _ = _leaves(tmp_path, monkeypatch)
    _fail_over(e, "root.a", "a_ok", "tree-1")
    ex = str(_leaf(e).assignee)
    _refused(e, D._signal(e, TaskId("root.a"), Signal.DELIVER, ex, result="r", self_validation="PASS",
                          artifact="tree-1"))
    assert e.rehanded(TaskId("root.a")), "the refusal is on the record"
    packet = P.executor_packet(e, _leaf(e), None)
    assert "REWORKING" in packet and not [w for w in TOLD if w in packet], packet
    e.stop()


def test_the_validations_build_is_said_past_a_refused_hand_in(tmp_path):
    e, agents, _ = project(tmp_path)
    e.emit_info("validate", f"root: {P.BUILT}`make` exited 2: no-compiler")
    e.emit_info("delegate", f"root: {P.HELD}a merge left unfinished in its place")
    e.wait_idle()
    said = P.executor_packet(e, e.graph.get_task(ROOT), None)
    assert "no-compiler" in said and "How the validation built your last delivery" in said, said
    assert not [w for w in TOLD if w in said], said
    e.stop()
