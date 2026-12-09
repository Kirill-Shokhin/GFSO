"""What bounds a machine's answering: its turns on one split since anything came of them.

The holder of a node issues its parts (§10.1). Whatever he is asked about that split, and whatever he answers, is one turn;
after `FREE_ANSWERS` of them without progress he BLOCKs the node (§11.2: a report, it refuses no one's move and ends no
contract, §12.15). One rule for every question and every answer. A list of the answers that do not count was bypassed by
the next kind of answer: a new deadline, a new node, a rewording.

A turn is a line of the pipeline log, told with where in the signal log it was made. Progress is read off the signal log."""
from __future__ import annotations

import re
from typing import Callable, Iterable

from gfso.core.protocol.validation import Role, required_role
from gfso.core.types import Signal, State
from gfso.engine.audit import AuditEntry

#: the turns a machine makes on one split without progress; as many answers are taken at the pace they come
FREE_ANSWERS = 24
#: the states a node waits on its issuer in, with a question he may be unable to answer
STANDING = frozenset({State.BLOCKED, State.CHALLENGED, State.ESCALATED})
#: the states a holder may say BLOCK from (§12.4): an offer he takes first
CAN_BLOCK = frozenset({State.OFFERED, State.EXECUTING, State.REWORKING})
#: how a turn's line starts, after whose split it was on; and a question's whose issuer said he cannot answer it
TURN, CANNOT = "its issuer's turn", "cannot be answered by its {}"
_AT, _OF = re.compile(r" at signal (\d+)\b"), re.compile(r" of (\S+)$")


def at(row: dict) -> int:
    """How long the signal log was when this line was written."""
    return int(m[1]) if (m := _AT.search(row["message"])) else 0


def counted(lines: list[dict], since: int, node: str, made: dict) -> int:
    """The turns `lines` hold after `since` that count: a part's first question in the run is free — thirty parts each
    asking once is healthy work, not a holder going round —, unless the holder made that part in the run himself
    (`made`: part → where its machine-made first version stands, after the run's first turn), or a chain of replacements would never be counted."""
    run = [r for r in lines if at(r) > since]
    asked, n, began = set(), 0, at(run[0]) if run else 0
    for r in run:
        part = m[1] if (m := _OF.search(r["message"])) else node
        free = part != node and part not in asked and made.get(part, -1) < began
        asked.add(part)
        n += not free
    return n


def names(words, what: str) -> bool:
    """Do `words` name `what` as a word of its own, not inside a longer name ("a" in "a.b")?"""
    return re.search(rf"(?<![\w.-]){re.escape(what)}(?![\w-]|\.\w)", words or "") is not None


def cites(words, node_id: str) -> bool:
    """Do `words` name `node_id` as a node: dotted, an id no word of prose is, or one word quoted as a name ("'root'",
    "`build`", «root») — a root named `root` is not cited by «the root cause»."""
    if "." in node_id:
        return names(words, node_id)
    q = re.escape(node_id)
    return re.search(rf"['\"`«]{q}['\"`»]", words or "") is not None


def progress(entries: list[AuditEntry], node: str, inside: set, above: Iterable[str], machine: Callable,
             goal: bool = False) -> int:
    """Where in the log the last progress under `node` stands, or -1 — its first version at least: a node of its split (`inside`) passed, a tree
    delivered that was not seen there, a person's own move as an issuer on any of these or on a node `above`. A machine's
    answer on `node` itself counts where nothing else has come since the one before: answered "go on" without end by a
    machine, the split would be paid for without end. At the `goal` the machine is the one counted, not one above it."""
    last, answered, seen, tree, issued = -1, False, set(), {}, False
    inside, above = {str(x) for x in inside} | {node}, {str(x) for x in above}
    for i, e in enumerate(entries):
        tid = str(e.task_id)
        if e.rejected or tid not in inside and tid not in above:
            continue
        real, issuers = False, required_role(e.signal) == Role.ISSUER
        if tid in inside:
            if e.signal == Signal.DELIVER:
                tree[tid] = e.artifact or e.commit
                fact = tree[tid] and ("tree", tree[tid], e.build)
            else:
                fact = e.signal == Signal.PASS and tid != node and ("passed", tid, tree.get(tid))
            real = bool(fact) and fact not in seen
            seen.add(fact)
        # …its first version is where the count starts
        first = tid == node and e.signal == Signal.ASSIGN and not issued
        issued = issued or first
        if real or first or issuers and not machine(e):
            last, answered = i, False
        elif tid == node and issuers and not answered and not goal:
            last, answered = i, True
    return last
