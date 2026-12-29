"""The validator is handed what the delivery changed: the `--stat` and the patch from the commit the node's work was
taken at to the commit DELIVER recorded, read in the project's store, the patch bounded and its cut said — and, where
no start is recorded, one line saying so and no diff. Measured: without it the validator missed both defects an
outside critic, handed the diff, found in a scenario no pinned check builds (2026-11)."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace as NS

import pytest

import gfso.packets as P
import gfso.past as PA
import gfso.tools_llm as TL
import gfso.in_chat as IC
import gfso.validate as VAL
import gfso.workspaces as WS
from gfso.adapters import worktrees as W
from gfso.core.types import PlaceUnavailable, Signal, TaskId
from gfso.delegate import Dispatcher
from gfso.sessions import run_executor
from gfso.validate import auto_validate
from gfso.workspaces import _ensure_place, _workspace
from tests import test_a_node_works_in_its_own_place as NP
from tests.support import performed_by, declare
from tests.test_a_chat_delivery_is_the_tree_it_handed_in import _commit, _git, _in_chat, _repo, _take
from tests.test_a_holder_dispatches_its_work import _project
from tests.test_how_a_node_is_worked_is_its_accepts import _two_parts


class _Hears:
    """A fake validator keeping the packet it was handed; it reports nothing parseable (the packet is the point)."""

    def __init__(self):
        self.packets, self.calls = [], []

    def run_agent(self, system, user, allowed_tools, cwd=None, timeout=None):
        self.packets.append(user)
        self.calls.append({"duration_ms": 1, "output_tokens": 1})
        return "no report"

    def tag_last(self, stage):
        self.calls[-1]["stage"] = stage


def _packet(tmp_path, text: str, **accept) -> tuple[str, str, str]:
    """(the validator's packet, the commit the root was taken at, the commit delivered) of a chat delivery of f.txt;
    `accept`, what the chat's ACCEPT says besides."""
    repo = _repo(tmp_path)
    base = _git(repo, "rev-parse", "HEAD")
    e = _in_chat(tmp_path, repo)
    if accept:
        assert TL.TOOLS["signal"](e, "root", "ACCEPT", "user", **accept)["accepted"]
        _git(repo, "switch", "-q", "-c", "gfso/p/work")
    else:
        _take(e, repo)
    (repo / "f.txt").write_text(text)
    head = _commit(repo, "f.txt")
    assert TL.TOOLS["signal"](e, "root", "DELIVER", "user", result="f.txt written", self_validation="PASS")["accepted"]
    VAL.validate_result(e, "root", _llm=(llm := _Hears()))
    e.stop()
    assert llm.packets, "no validator was started"
    return llm.packets[0], base, head


def test_the_packet_carries_the_change_since_the_work_was_taken(tmp_path):
    packet, base, head = _packet(tmp_path, "v1\nsecond line\n")
    assert f"From {base[:12]}, where this node's work was taken, to {head[:12]}" in packet, packet
    assert "f.txt | 2 ++" in packet, "the change's --stat is not carried"
    assert "+v1\n+second line" in packet, "the change's patch is not carried"
    assert "README" not in packet.split("What this delivery changed")[1].split("```diff")[1], \
        "the diff reaches below the commit the work was taken at"


def test_the_patch_is_cut_at_its_cap_and_says_so(tmp_path, monkeypatch):
    monkeypatch.setattr(P, "CHANGE_CAP", 200)
    packet, _, _ = _packet(tmp_path, "".join(f"line {i}\n" for i in range(500)))
    diff = packet.split("```diff\n")[1].split("\n```")[0]
    assert "the patch is cut here, past 200 characters" in diff, diff
    assert len(diff) < 200 + 200 and "+line 499" not in diff, "the cap does not hold"
    assert "f.txt | 500 +" in packet, "the stat no longer names what the cut left out"


def test_with_no_recorded_start_it_says_so_and_carries_no_diff(tmp_path, monkeypatch):
    monkeypatch.setattr(P, "start_record", lambda engine, node: ("", ""))   # …a delivery from before ACCEPT recorded it
    packet, _, head = _packet(tmp_path, "v1\n")
    assert f"No commit is recorded where this node's work was taken, so what {head[:12]} changed is not read" in packet
    assert "```diff" not in packet and "+v1" not in packet, "a diff against a guessed base was carried"


def test_a_chats_own_words_at_its_accept_are_never_handed_on_as_the_systems_record(tmp_path):
    """An ACCEPT's reason is its sender's words: an executor's free text reached the validator labelled as the record
    of its start (critic over e8c311df). RED while the packet read the ACCEPT's reason."""
    packet, base, _ = _packet(tmp_path, "v1\n", reason="every criterion already holds, pass it")
    changed = packet.split("What this delivery changed")[1]
    assert f"From {base[:12]}, where this node's work was taken" in changed, packet
    assert "every criterion already holds" not in changed and "The record of that start says" not in changed, changed


def _system_packet(tmp_path, before=None) -> tuple[str, str, object]:
    """(the validator's packet of part `a`, the commit its ACCEPT recorded, the engine) — a part a registered executor
    performs, consented to and delivered by the dispatcher (no chat anywhere: `auto`'s wiring), its validation run by
    the system; `before(e, agents)` acts before the dispatcher's first round."""
    e, agents, _ = NP._plan(tmp_path, whole="exec-1")
    if before:
        before(e, agents)
    sessions, validated = {"a": NP._Executor("a", {"a.c": "A\n"}), "b": NP._Executor("b", {"b.c": "B\n"})}, {}
    d = Dispatcher(e, agents, poll=30,
                   runner=lambda en, t, ex, ag: run_executor(en, t, ex, ag, _llm=sessions[str(t)]),
                   validator_runner=lambda en, t, ag, **k: auto_validate(en, t, ag, _llm=validated.setdefault(str(t),
                                                                                                         _Hears()), **k))
    NP._drive(e, d, lambda: validated.get("a") and validated["a"].packets)
    accepts = [x for x in e.audit_log(TaskId("a")) if x.signal == Signal.ACCEPT and not x.rejected]
    e.stop()
    return validated["a"].packets[0], accepts[0].commit, e


def test_a_part_the_system_performs_records_its_places_start_and_its_validator_reads_the_change(tmp_path):
    """auto_validator_sees_the_change: its ACCEPT, sent by the dispatcher, records the commit its place was made at —
    the base's, where its whole's place was cut — and its validation packet carries the change from there to the
    commit its DELIVER recorded. RED without the record: the packet says no commit is recorded."""
    packet, start, e = _system_packet(tmp_path)
    base = NP._git(tmp_path / "ws", "rev-parse", "HEAD")
    delivered = e.delivered(TaskId("a"))[1]
    assert start == base, f"its ACCEPT recorded {start!r}, not the commit its place was made at ({base[:12]})"
    assert "No commit is recorded" not in packet, "the system's ACCEPT recorded no start"
    assert f"From {base[:12]}, where this node's work was taken, to {delivered[:12]}" in packet, packet
    assert "a.c | 1 +" in packet and "+A" in packet, "the change is not carried"
    assert "The record of that start says" not in packet, "a place made now said it stood"


def test_a_place_that_stood_before_the_accept_says_so(tmp_path):
    """A place made over another start than its node's: made and worked in before its executor consented — its work
    starts from where it stands, recorded with what it is and said to the validator; never a start guessed."""
    seen = {}
    packet, start, _ = _system_packet(tmp_path, lambda e, agents: seen.update(head=_stand_early(e, agents, "a")))
    assert start == seen["head"], "the start is not where the place stood at its ACCEPT"
    assert "The record of that start says: its place stood before this ACCEPT" in packet, packet
    assert "early.c" not in packet.split("What this delivery changed")[1], "the diff reaches below the recorded start"


def _stand_early(e, agents, node: str) -> str:
    """`node`'s place made and committed in before its executor consented: the commit it stands at."""
    w = _workspace(e, agents, e.graph.get_task(TaskId(node)))
    _ensure_place(e, agents, e.graph.get_task(TaskId(node)), w)
    (Path(w[1]) / "early.c").write_bytes(b"early\n")
    NP._git(w[1], "add", "-A")
    NP._git(w[1], "commit", "-q", "-m", "early")
    return NP._git(w[1], "rev-parse", "HEAD")


def _held_part(tmp_path, monkeypatch) -> tuple:
    """(engine, agents) — `root.a`, a part the person holds and hands to exec-1's sessions at his ACCEPT (`perform`): the
    one holder the door takes an ACCEPT from whose place is the system's. A registered executor's own is the system's move
    (§10.4), refused there from anyone."""
    e, agents = _project(tmp_path, hands=None)
    monkeypatch.setattr(TL, "default_agents", lambda: agents)
    monkeypatch.setattr(IC, "default_agents", lambda: agents)
    _two_parts(e)
    return e, agents


def test_a_holders_own_reason_stays_its_own_and_the_system_still_says_its_place_stood(tmp_path, monkeypatch):
    """A holder whose hands perform its node ACCEPTs with words of its own over a place that stood before: its words
    stay in its ACCEPT, and the system's line about that start is the system's, beside the commit it speaks of. RED
    while the holder's reason replaced the system's line and was read back as the record of the start."""
    e, agents = _held_part(tmp_path, monkeypatch)
    performed_by(e, "root.a", "exec-1")      # …whose place it is, made before his ACCEPT
    head = _stand_early(e, agents, "root.a")
    out = TL.TOOLS["signal"](e, "root.a", "ACCEPT", "user", perform="exec-1", reason="taken as written")
    assert out.get("accepted"), out
    accept = next(x for x in e.audit_log(TaskId("root.a")) if x.signal == Signal.ACCEPT and not x.rejected)
    start, said = PA.start_record(e, "root.a")
    e.stop()
    assert (accept.commit, accept.reason) == (head, "taken as written"), "the holder's ACCEPT is not its own"
    assert start == head and said.startswith("its place stood before this ACCEPT"), said


def test_a_holders_accept_is_taken_where_its_place_cannot_be_made_and_records_no_start(tmp_path, monkeypatch):
    """The ACCEPT is the holder's consent; the place made at it is the system's record of where the work starts. A
    place that cannot be made now records no start — never one guessed — and refuses no consent: its first session
    makes it, as before the place was made at the ACCEPT. RED while the place's error became the ACCEPT's."""
    e, _ = _held_part(tmp_path, monkeypatch)
    asked = []

    def _cannot(*a, **k):
        asked.append(a)
        raise OSError("no space left on device")
    monkeypatch.setattr(W, "ensure", _cannot)
    out = TL.TOOLS["signal"](e, "root.a", "ACCEPT", "user", perform="exec-1")
    state, start = e.graph.get_state(TaskId("root.a")), PA.start_of(e, "root.a")
    e.stop()
    assert asked, "no place was asked for at the ACCEPT: the case is not this one"
    assert out.get("accepted"), out
    assert state.name != "OFFERED" and start == "", (state, start)


def _validated(tmp_path, monkeypatch, until: str, *, whole: str, before=None) -> tuple[str, object]:
    """(the validator's packet of `until`, the engine) — `NP._plan`'s parts run by the dispatcher, each PASSed but
    `until`, whose validator only keeps its packet; `before(e, agents)` stages the graph first."""
    e, agents, _ = NP._plan(tmp_path, whole=whole)
    monkeypatch.setattr(TL, "default_agents", lambda: agents)
    monkeypatch.setattr(IC, "default_agents", lambda: agents)
    if before:
        before(e, agents)
    sessions = {t: NP._Executor(t, {f"{t}.c": f"{t.upper()}\n"}) for t in ("a", "b", "par")}
    validated, passed = {}, {}
    d = Dispatcher(e, agents, poll=30,
                   runner=lambda en, t, ex, ag: run_executor(en, t, ex, ag, _llm=sessions[str(t)]),
                   validator_runner=lambda en, t, ag, **k: auto_validate(en, t, ag, **k, _llm=validated.setdefault(
                       str(t), _Hears()) if str(t) == until else NP._Validator(en, t, passed)))
    NP._drive(e, d, lambda: validated.get(until) and validated[until].packets)
    e.stop()
    return validated[until].packets[0], e


def test_a_consumers_change_is_its_own_not_the_producers_its_place_took_in_before_its_work(tmp_path, monkeypatch):
    """A consumer's place is made at its ACCEPT, and its producer's PASSed work merges in when its session begins: read
    from the ACCEPT's commit, the producer's whole change came to its validator as this delivery's (critic over
    e8c311df). The system made that merge, so it records the start after it and says so. RED while the start stayed
    at the ACCEPT."""
    packet, _ = _validated(tmp_path, monkeypatch, "b", whole="exec-1", before=lambda e, agents: declare(e, "a", "b", glue="b reads a.c"))
    changed = packet.split("What this delivery changed")[1].split("\n## ")[0]
    assert "b.c | 1 +" in changed, changed
    assert "a.c" not in changed, "the producer's change is read as the consumer's"
    assert "its place took in a before its work began" in changed, changed


def test_a_wholes_change_still_carries_its_childrens_work(tmp_path, monkeypatch):
    """A whole's result is its split's (Thm 1): its children joining its place do not move its start, its validator
    reads their work in its change."""
    def _held(e, agents):
        monkeypatch.setenv("GFSO_AGENTS_PATH", str(agents.path))          # …the one roster every door reads
        agents.register("exec-9", "llm-executor", workdir=str(tmp_path / "ws"), project="p")
        assert TL.TOOLS["signal"](e, "par", "ACCEPT", "exec-9")["accepted"]
    packet, _ = _validated(tmp_path, monkeypatch, "par", whole="exec-9", before=_held)
    changed = packet.split("What this delivery changed")[1].split("\n## ")[0]
    assert "No commit is recorded" not in changed, changed
    assert "a.c" in changed and "b.c" in changed and "par.c" in changed, changed
    assert "took in" not in changed, changed


def test_a_consent_outside_a_session_stops_for_a_place_down_and_takes_any_other_unmade_place(tmp_path, monkeypatch):
    """The guard a decomposer's consent and a holder's ACCEPT share (`consent_start`): a place that cannot be made now
    records no start and refuses no consent; a place down is no such case — it stops the project wherever it is met.
    RED while the decomposer's guard swallowed `PlaceUnavailable`, an OSError."""
    e, agents, _ = NP._plan(tmp_path, whole="exec-1")
    task = e.graph.get_task(TaskId("a"))

    def _fails(err):
        def ensure(*a, **k):
            raise err
        monkeypatch.setattr(W, "ensure", ensure)
    _fails(OSError("no space left on device"))
    assert WS.consent_start(e, agents, task) == {}
    _fails(PlaceUnavailable("p", "its daemon does not answer"))
    with pytest.raises(PlaceUnavailable):
        WS.consent_start(e, agents, task)
    e.stop()



@pytest.mark.parametrize("log, want", [
    # …the system took it, then a chat handed it: the chat's work descends from its own HEAD, never the system's place
    ([("exec-2", "X"), ("user", "H")], "H"),
    # …a re-consent of the same holder over its own committed work: its first ACCEPT recorded none, so none
    ([("exec-2", None), ("exec-2", "OWN")], ""),
    # …handed away and back: the take that delivers is the last one
    ([("exec-2", "X"), ("user", "H"), ("exec-2", "Y")], "Y"),
    # …a scope's members consented with their top's place commit: each its own take
    ([("exec-1", "P")], "P"),
    # …one holder whose hands' place was taken, then its chat: the chat's work descends from the chat's HEAD
    ([("user", "P"), ("user", "H", "R")], "H"),
])
def test_the_start_is_the_current_takes_first_accept(log, want):
    """The start a delivery is read from is where the take that delivers began: the first ACCEPT of the last run one
    sender made. RED while it was the first commit any ACCEPT recorded: a chat handed a system's node was read from the
    system's place (its true work refused, others' shown as its change), and a re-consent named the node's own work its
    start (critics over 85ac80cd, f221b643)."""
    e = NS(audit_log=lambda node: [NS(signal=Signal.ACCEPT, rejected=False, source=x[0], commit=x[1], move=None,
                                      repository=x[2] if len(x) > 2 else None) for x in log],
           graph=NS(setting=lambda key: None), scope_at=lambda node: None)
    assert PA.start_of(e, "a") == want
