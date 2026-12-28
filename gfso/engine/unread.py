"""The moves of sessions whose stream is not read to its end as the session's own word: one record a node, {executor, move,
session, process, cap, blockers, glue} — put by the step that lands the move, saved with it. It ends by that stream read
clean (`loop.read_clean`) or by the node's next accepted move, its issuer's; a TIMEOUT that hands the node on keeps it.
While the node stands where the move left it nothing is settled or started on it (`blocker`), and what a BLOCK records of other nodes
waits in it. `ended`: why that stream will not be read clean, once noted; whether it will is asked at each read (`ended`)."""
from __future__ import annotations

import json
from typing import Callable, Optional

from gfso.core.graph import Graph
from gfso.core.types import TERMINAL_STATES, Signal, SignalData, State

KEY = "unread_streams"
#: how the text of a stop on such moves begins
STOPPED = ("The moves below are to be looked at. Nothing is settled on them and no validation of them starts. Starting the "
           "project again (`start_project`, or Start on the page) lifts this stop and takes none of them: each ends by its "
           "node's issuer, whom `next_steps` tells the moves, or by the system where it makes that issuer's moves, "
           "re-issuing the node as it stands. ")
#: where each move leaves its node, how its executor makes it again, and its issuer's own answer there
_LEFT = {"DELIVER": (State.VALIDATING, "hands it in", "FAIL it"), "CHALLENGE": (State.CHALLENGED, "disputes it", "REJECT_CHALLENGE"),
         "BLOCK": (State.BLOCKED, "blocks", "RESOLVE_BLOCK"), "ACCEPT": (State.EXECUTING, "consents to it", None)}


#: why the session of a record is gone, or "" while it runs: a process's life is the OS's to say, past this stdlib core, so set
#: where sessions are run (`reports.gone`)
gone: Callable = lambda rec: ""


def ended(rec: dict) -> str:
    """Why the stream of `rec`'s session will never be read clean — noted on it, or its session is gone —, or "" while it
    runs. THE ONE ANSWER every reader has, whoever has noted it yet: noted by a dispatcher alone, a session that died with
    its server read as one to wait for until somebody acted."""
    return rec.get("ended") or gone(rec)


def marks(graph: Graph) -> dict:
    """{node: its record}."""
    return json.loads(graph.setting(KEY) or "{}")


def _changed(graph: Graph, change) -> None:
    """`change(records)` in one act on the store."""
    def swap(get):
        """The records as they stand, changed."""
        change(held := json.loads(get(KEY) or "{}"))
        return {KEY: json.dumps(held)}
    graph.swap_settings(swap)


def keep(graph: Graph, sd: SignalData) -> None:
    """The record an accepted move leaves of its node: its own, where a session made it, else none — a TIMEOUT that does
    not settle the node leaves the record that stands."""
    tid, session = str(sd.task_id), sd.act.session if sd.act is not None else None
    if sd.signal == Signal.TIMEOUT and graph.get_state(sd.task_id) not in TERMINAL_STATES:
        return
    if session or tid in marks(graph):
        _changed(graph, lambda held: (held.pop(tid, None), session and held.update({tid: {
            **session, "move": sd.signal.name, "blockers": [str(b) for b in sd.blockers], "glue": sd.reason or ""}})))


def note(graph: Graph, task_id, session: str, ended: str) -> bool:
    """Why its stream will not be read clean, put on the node's record while it is `session`'s; was it?"""
    noted = False

    def change(held):
        """…that one record."""
        nonlocal noted
        if noted := (rec := held.get(str(task_id)) or {}).get("session") == session:
            rec["ended"] = ended
    _changed(graph, change)
    return noted


def drop(graph: Graph, task_id, session: str) -> Optional[dict]:
    """The node's record taken off, where it is `session`'s."""
    rec = marks(graph).get(str(task_id))
    if rec is None or rec["session"] != session:
        return None
    _changed(graph, lambda held: held.pop(str(task_id), None))
    return rec


def stop_said(graph: Graph) -> Optional[str]:
    """What a stop says of every such move standing now, or None."""
    said = [f"{tid}: {r['move']} by {r['executor']}: {why}" for tid, r in marks(graph).items() if (why := ended(r))]
    return STOPPED + "; ".join(said) if said else None


def said(graph: Graph, task_id) -> str:
    """The node's move whose stream is not read clean and why, for whoever decides on the node; "" where none stands."""
    if not (rec := marks(graph).get(str(task_id))):
        return ""
    named = f" naming {', '.join(rec['blockers'])}" if rec["blockers"] else ""
    return (f"the {rec['move']}{named} on '{task_id}' was made in a session of {rec['executor']}, "
            + (f"and it is not taken as that session's own word: {why}" if (why := ended(rec)) else
               "whose stream is not read to its end yet") + ". ")


def blocker(graph: Graph, task_id) -> Optional[dict]:
    """Why nothing is settled on this node's move yet — {ended, noted, why, opens_with}; `noted`: the
    end is on the record, the project stopped with it — or None. Each act it bars acts on the
    move's word; those it names are the issuer's own, act on his, and end the wait (§12.16 (ii))."""
    rec = marks(graph).get(str(task_id))
    if not rec or graph.get_state(task_id) != _LEFT[rec["move"]][0]:
        return None
    _, again, answer = _LEFT[rec["move"]]
    own = (f"re-ASSIGN it as it stands (`reassign` to its own executor: the packet and the work are kept, and the executor "
           f"{again} again in a clean session), " + (f"or {answer}, " if answer else "") + "or CANCEL it")
    cap = f" (its time cap, {rec['cap']} s, bounds it)" if rec["cap"] else " (its time cap bounds it)"
    return {"ended": (over := bool(ended(rec))), "noted": bool(rec.get("ended")),
            "why": said(graph, task_id).removesuffix(". "),
            "opens_with": f"Its issuer may {own}" if over else
                          f"Wait for that session's end{cap}; or its issuer may, now, {own}"}
