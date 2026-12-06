"""A resumed conversation keeps its name: the party is the conversation, its process only the witness that it lives
(§10.4) — `claude --resume` continues the same conversation id in a new process, and its console carries the name the
conversation took with no new `act_as`, the carrying said once, its moves keeping the taking connection's `as:` (Thm
11). Only where the old console's process is gone and nobody took the name since: two live processes of one
conversation would be two parties (Del unique, §2.6). A conversation after `/clear` joins the line through the Stop
hook's `session_id` (docs/notes/PAUSE_CLOCKS_AND_RESUME.md §B)."""
import json

import psutil
import pytest

from gfso import hold as H, signin
from tests.test_a_connection_signs_as_its_principal import door  # noqa: F401 — the fixture
from tests.test_a_running_console_takes_a_streams_name import (_accepted_via, _as_taken_by, _end, _hook, _lease, _procs,
                                                              _stream, go)  # noqa: F401 — the fixture


@pytest.fixture
def at(go, monkeypatch, tmp_path):
    """The door, its sign-in state this test's own: no holding another test left under a console stands in the way."""
    monkeypatch.setenv("GFSO_DATA_DIR", str(tmp_path))
    return go


def _took(go, lease, console, bridge, sid, name):
    """A console in conversation `sid` takes `name`."""
    signin.record_console(lease, bridge=bridge, console=console, conversation=sid)
    assert go(lease, "act_as", name=name)["name"] == name


def _resumed(lease, console, sid):
    """`claude --resume <sid>`: a new console process, its bridge launched in the same conversation."""
    signin.record_console(lease, bridge=psutil.Process(), console=console, conversation=sid)


def test_a_resumed_conversation_in_a_new_console_signs_as_its_name_and_its_hook_holds_it(at, capsys):
    """CONTROL: a holding keyed by the console process alone (e2c1f0bd) — the resumed console signs as no one and the
    hook says «seam not held: this console signs as no one»."""
    e, go = at
    _stream(e, go, "engR")
    old, new = _lease(), _lease()
    with _procs(3) as (old_console, old_bridge, new_console):
        _took(go, old, old_console, old_bridge, "X", "engR")
        was, now = (json.dumps(signin.stamp(p)) for p in (old_console, new_console))
        _end(old_bridge)
        _end(old_console)                                             # …the console is gone (a reboot, `/exit`)
        _resumed(new, new_console, "X")
        assert go(new, "act_as").get("signs_as") == "engR"
        go(new, "signal", task_id="engR-root", signal="ACCEPT")
        e.wait_idle()
        assert _accepted_via(e, "engR-root") == [("engR", _as_taken_by(old))]
        out = H.decide({}, "default", _hook(e, new))
        assert out.get("decision") == "block" and "engR-root" in out["reason"], out
        said = [x for x in capsys.readouterr().err.splitlines() if "conversation X resumed" in x]
        assert len(said) == 1 and "`engR`" in said[0], said
        assert signin._held("SELECT lease FROM holds WHERE name = 'engR'") == [(signin._hash(old),)]
        rows = signin._held("SELECT name, conversation, source, dest FROM carries")
        assert rows == [("engR", "X", was, now)], rows
        assert "carried here at" in go(new, "act_as")["how"], "the carry unread where the holding is read"


def test_another_conversation_in_a_new_console_signs_as_no_one(at):
    """CONTROL: the carry not keyed by the conversation — any dead console's name passes to a stranger."""
    e, go = at
    _stream(e, go, "engY")
    old, new = _lease(), _lease()
    with _procs(3) as (old_console, old_bridge, new_console):
        _took(go, old, old_console, old_bridge, "X", "engY")
        _end(old_bridge)
        _end(old_console)
        _resumed(new, new_console, "Y")
        assert go(new, "act_as").get("signs_as") is None
        assert "signs as no one" in H.decide({}, "default", _hook(e, new)).get("systemMessage", "")


def test_while_the_old_console_lives_the_name_stays_with_it(at):
    """Two live processes of one conversation are two parties: the resumed one signs as no one and is refused the name
    — the old console alive, its bridge alive or gone. CONTROL: the carry by the old console's live bridge record
    (`_live`), not its process — a console whose bridge crashed loses its name to its own resumed copy; no liveness
    check at all — the name taken from a working console."""
    e, go = at
    _stream(e, go, "engL")
    old, new, again = _lease(), _lease(), _lease()
    with _procs(4) as (old_console, old_bridge, new_console, other_console):
        _took(go, old, old_console, old_bridge, "X", "engL")
        _resumed(new, new_console, "X")
        assert go(new, "act_as").get("signs_as") is None
        out = go(new, "act_as", name="engL")
        assert out.get("refused") and "held by another connection" in out["error"], out
        _end(old_bridge)                                              # …its bridge gone, the console still running
        _resumed(again, other_console, "X")
        assert go(again, "act_as").get("signs_as") is None


def test_a_name_taken_meanwhile_reads_lost_in_the_resumed_console(at):
    """CONTROL: the carry takes the name back from its new holder — the resumed console signs as it."""
    e, go = at
    _stream(e, go, "engT")
    old, theirs, new = _lease(), _lease(), _lease()
    with _procs(5) as (old_console, old_bridge, their_console, their_bridge, new_console):
        _took(go, old, old_console, old_bridge, "X", "engT")
        _end(old_bridge)
        _end(old_console)
        _took(go, theirs, their_console, their_bridge, "Z", "engT")   # …another console took it while X was away
        _resumed(new, new_console, "X")
        back = go(new, "act_as")
        assert back.get("signs_as") is None and "another connection took it" in back["lift"], back
        assert go(theirs, "act_as").get("signs_as") == "engT"


def test_a_conversation_after_clear_joins_the_line_through_the_hook(at, monkeypatch):
    """The bridge keeps the id it was launched in; the Stop hook reports the conversation the console is in now, and a
    resume of it carries the name. CONTROL: the hook recording no `session_id` — the resumed conversation signs as no
    one."""
    e, go = at
    _stream(e, go, "engK")
    old, new = _lease(), _lease()
    with _procs(3) as (old_console, old_bridge, new_console):
        _took(go, old, old_console, old_bridge, "X", "engK")
        monkeypatch.setattr(signin, "console_lease", lambda: old)    # …the hook runs from that console's shell
        H.decide({"session_id": "Y"}, "default", _hook(e, old))        # …a Stop after `/clear` into Y
        _end(old_bridge)
        _end(old_console)
        _resumed(new, new_console, "Y")
        assert go(new, "act_as").get("signs_as") == "engK"


def test_a_bridge_launched_after_clear_joins_the_line_with_no_hook(at):
    """With no Stop hook, a bridge the console launches in its new conversation brings it into the line. CONTROL: the
    record of a console that already holds a name joining nothing — the resumed conversation signs as no one."""
    e, go = at
    _stream(e, go, "engB")
    old, later, new = _lease(), _lease(), _lease()
    with _procs(4) as (old_console, old_bridge, later_bridge, new_console):
        _took(go, old, old_console, old_bridge, "X", "engB")
        signin.record_console(later, bridge=later_bridge, console=old_console, conversation="Y")    # …`/mcp` in Y
        for p in (old_bridge, later_bridge, old_console):
            _end(p)
        _resumed(new, new_console, "Y")
        assert go(new, "act_as").get("signs_as") == "engB"
