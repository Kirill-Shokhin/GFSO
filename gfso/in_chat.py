"""The work a chat performs in the person's own repository (`perform="in_chat"`): the branch it goes on, what its
DELIVER names and is refused for, and what it hears at its root's PASS — read in the person's git, written nowhere.

The verb registry reads it at the door's `signal` and at a plan handed in as a file; it reads nothing of the registry.
"""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Optional

from gfso import past, store
from gfso.adapters import git as G, worktrees as W
from gfso.adapters.execution import component
from gfso.config import DEFAULT_PROJECT
from gfso.core.graph.model import hands_at
from gfso.core.types import HOST, AgentsRefused, PlaceUnavailable, RoleLost, Signal, State, TaskId
from gfso.engine import Engine
from gfso.observe import holds, on_the_base, pin_key
from gfso.places import cheap_to_ask
from gfso.roster import default_agents
from gfso.executions import execution_of, performed_in, refuse_lost
from gfso.workspaces import accepted_branch, consent_start, no_session_would_start, performer, repository, validator_workdir


def work_branch(engine: Engine) -> str:
    """The branch of the person's repository the work performed in their own chat goes on (`in_chat`): the system's, by
    name, so their checked-out branches stay theirs; what its root's PASS accepts is named `accepted_branch` there."""
    return f"gfso/{component(engine.project_name or DEFAULT_PROJECT)}/work"


def switches_branches(engine: Engine, node) -> bool:
    """Does a chat performing `node` switch the person's checkout to the work's branch and back? Not in a stream below
    the goal: its checkout is shared with the other streams' holders, so a switch would move their work under them — the
    holder commits where it works, and its ask's PASS lands nothing (slice 1's boundary). A stream whose top is the goal
    itself is the project's one."""
    return (s := engine.scope_at(node)) is None or engine.graph.get_parent(TaskId(s["top"])) is None


def on_their_branch(engine: Engine, place) -> str:
    """What a chat performing its work at `place` hears where that repository stands anywhere but the work's branch —
    their own, the accepted one, a detached HEAD — or "". Said, never refused: the repository is the chat's own tools', and no check of where it stands holds what is
    committed next; their branches stay theirs by the work going where the system names (`work_branch`). A client told
    the person "your main did not change" over commits it made on main (s20g1)."""
    if not (place and W.is_repo_top(place)):
        return ""
    on = W.git(place, "symbolic-ref", "-q", "--short", "HEAD").stdout.strip()
    if on == work_branch(engine):
        return ""
    return (f"{place} is the person's own working tree, standing on {f'`{on}`' if on else 'a detached HEAD'}: what you "
            f"commit there lands on it. Work on the system's branch — `git switch -c {work_branch(engine)}` (`git switch "
            f"{work_branch(engine)}` once it exists) before your first commit, which changes their checkout — tell the "
            f"person so in one line, and switch it back to `{on or 'where it stood'}` once the work is delivered")


def onto_the_work(engine: Engine, place) -> str:
    """The person's checkout at `place` moved onto the work's branch by the system at the go — the person's act that
    puts the work in his tree —, so no chat moves it: made at his HEAD where the branch is new, which changes no file;
    switched to where it stands already, which git refuses where his uncommitted files would be overwritten. What the
    chat hears: where his tree stands now, or, where git refused, the move left to it (`on_their_branch`); "" where it
    stood there already or is no repository's top. The root's PASS moves it back (`back_to_their_branch`)."""
    if not (place and W.is_repo_top(place) and (theirs := on_their_branch(engine, place))):
        return ""
    wb, on = work_branch(engine), W.git(place, "symbolic-ref", "-q", "--short", "HEAD").stdout.strip()
    tip = W.git(place, "rev-parse", "--verify", "-q", f"refs/heads/{wb}").stdout.strip()
    # …made anew at his HEAD only where nothing of it is lost: a branch an earlier goal left, its tip in his history or
    # in what was accepted — switched to as it stood, it put his files back to that goal's (critic over this change)
    spent = not tip or any(W.git(place, "merge-base", "--is-ancestor", tip, r).returncode == 0
                           for r in ("HEAD", f"refs/heads/{accepted_branch(engine)}"))
    if not spent:          # …no switch said either: the chat's would put his files back to that work's
        return (f"`{wb}` at {place} holds work no goal accepted (at {tip[:12]}): not moved there, nor made anew. Tell "
                f"the person: keep it, or remove that branch so the work's is made at his HEAD, and give the go again")
    head = W.git(place, "rev-parse", "HEAD").stdout.strip()
    if W.git(place, "switch", "-q", "-C", wb).returncode:
        return theirs
    return (f"{place}, the person's own working tree, stands on `{wb}` now — moved there by the system from "
            f"{f'`{on}`' if on else 'a detached HEAD'} for the work, and back at the root's PASS (a goal ended otherwise "
            f"leaves it there: `git switch {on or f'--detach {head[:12]}'}`): tell them so in one line")


def _past(place, start: str, head: str) -> bool:
    """Has `head`, read in the git at `place`, moved past `start` — differs and descends from it (any head, where no start
    is recorded)?"""
    return bool(head) and head != start and (not start or W.git(
        place, "merge-base", "--is-ancestor", start, head).returncode == 0)


#: the setting holding the pins the go ran over the base that did not hold there, with the tree they ran over
RED_ON_THE_BASE = "red_on_the_base"


def _red_over_the_start(engine: Engine, t, place, start: str, commit: str) -> list:
    """[(criterion, pin)] of the node `t` a delivery of `commit` cannot pass where its tree is the start's — an empty delivery —
    and the pin, one the system decides alone, ran over that very tree at the go and did not hold (`RED_ON_THE_BASE`):
    the go's record alone. An unchanged tree is a delivery only where the node's checks can hold over it — the work
    committed before the go entered as the start —: refused elsewhere, its sender's lift the work itself (§12.16 (ii)).
    [] where nothing says so."""
    tree = lambda rev: W.git(place, "rev-parse", "--verify", "-q", f"{rev}^{{tree}}").stdout.strip()
    rec = json.loads(engine.graph.setting(RED_ON_THE_BASE) or "{}")
    if not (start and rec.get("pins") and (at := tree(commit)) and at == tree(start) == rec.get("tree")):
        return []
    red = set(rec["pins"])
    return [(c, p) for c in (t.spec.criteria if t else ()) for p in c.check or () if pin_key(p) in red]


def _still_red_here(ex, place, commit: str, pins: list) -> tuple[list, bool]:
    """(`pins` that still fail, whether they ran again): where the checks run on this host, what they read beyond the
    tree (a program, a service) may have changed since the go, so they run again over `place` standing on `commit`'s
    tree, and only one that fails again refuses — what the person installs meanwhile lifts it. Not run — another
    execution, another tree there, a copy that failed, no row —: as the go saw them."""
    if not (pins and ex.files is HOST and W.git(place, "rev-parse", "HEAD^{tree}").stdout.strip()
            == W.git(place, "rev-parse", f"{commit}^{{tree}}").stdout.strip()):
        return pins, False
    try:
        rows = on_the_base(ex, pins, place)
    except OSError:
        return pins, False
    ran = {(p.command, p.inputs): r for _, p in pins if "rc" in (r := rows.get((p.command, p.inputs)) or {})}
    return [(c, p) for c, p in pins if not ((r := ran.get((p.command, p.inputs))) and "stdout" in r and holds(r, p))], bool(ran)


def _held_over_the_start(engine: Engine, tid, place, start: str) -> bool:
    """Did the go run its checks over the start's very tree and see none of `tid`'s fail there — the work committed
    before the go, its empty delivery admitted (`_red_over_the_start`)?"""
    rec = json.loads(engine.graph.setting(RED_ON_THE_BASE) or "{}")
    return bool(start and rec.get("tree") and rec["tree"] == W.git(
        place, "rev-parse", "--verify", "-q", f"{start}^{{tree}}").stdout.strip()
        and not _red_over_the_start(engine, engine.graph.get_task(TaskId(str(tid))), place, start, start))     # …the go's record: nothing runs to word a refusal


def _decided_by_no_tree(engine: Engine, tid) -> bool:
    """Is every criterion of `tid` pinned, and only in words — a reader's check (`Probe.in_words`), no command the
    system runs over a tree deciding any of it? Its result may then be an event observed at contact (§3.5) — a call
    held —, which no commit holds: its DELIVER of the start (`serves=[]`, its sender's word that its change serves none)
    is the report of what happened, refused only by a bar whose lift is a commit made for the bar (§12.16 (ii))."""
    t = engine.graph.get_task(TaskId(str(tid)))
    return bool(t and t.spec.criteria) and all(c.check and all(p.in_words for p in c.check) for c in t.spec.criteria)


def _trees(place) -> list:
    """[(path, HEAD, branch or "")] of the work trees of `place`'s repository, its main one first."""
    out = []
    for entry in W.git(place, "worktree", "list", "--porcelain").stdout.split("\n\n"):
        lines = dict(ln.split(" ", 1) for ln in entry.splitlines() if " " in ln)
        if lines.get("worktree") and lines.get("HEAD"):
            out.append((str(Path(lines["worktree"])), lines["HEAD"], lines.get("branch", "").removeprefix("refs/heads/")))
    return out


def _work_tip(engine: Engine, tid, top) -> Optional[tuple]:
    """(where the work's branch is checked out, else `top`; its tip) where the mode works on the system's branch
    (`work_branch`) and the work moved it past where it started — the commit a chat that names none delivers —, or
    None. Never a HEAD by inference: the person's main tree at his own commit was validated as the agent's work, and a
    linked worktree's work went unnamed until the start itself was handed in (critics over ac9dcaa, f96cb2b)."""
    wb = work_branch(engine)
    tip = W.git(top, "rev-parse", "--verify", "-q", f"refs/heads/{wb}^{{commit}}").stdout.strip()
    if not (switches_branches(engine, tid) and _past(top, past.start_of(engine, tid), tip)):
        return None
    return next((p for p, _, b in _trees(top) if b == wb), top), tip


def _past_the_start(engine: Engine, tid, top, start: str) -> list:
    """The work trees and branches of `top`'s repository standing past `start` — the linked ones, and the work's branch
    wherever it stands —, as the places a DELIVER names: never the person's main tree on his own branch nor his
    branches, which only the sender knows to be the work."""
    wb, trees = work_branch(engine), _trees(top)
    theirs = {json.loads(engine.graph.setting(f"{past.CHAT_START}{tid}") or "{}").get("branch"),
              *(b for *_, b in trees[:1] if b != wb)}
    there = [f"`place={p}` (at {h[:12]})" for i, (p, h, b) in enumerate(trees) if (i or b == wb) and _past(top, start, h)]
    held = {b for *_, b in trees}
    return there + [f"`place={h}` (branch `{b}`)" for b, h in (ln.split(" ", 1) for ln in W.git(
        top, "for-each-ref", "--format=%(refname:short) %(objectname)", "refs/heads").stdout.splitlines() if " " in ln)
        if b not in held | theirs and _past(top, start, h)]


def _changed(place) -> list:
    """The tracked files changed and not committed at `place` — work its sender did there; never an untracked file, which
    may be anyone's (another stream's, the person's)."""
    seen = G.run(place, "status", "--porcelain", "-z", "--untracked-files=no", plain=True).stdout
    return [line[3:] for line in seen.split("\0") if line[3:]]


def _head_past(top, start: str) -> str:
    """`top`'s HEAD where it stands past `start`, on whatever branch or none, else ""."""
    head = W.git(top, "rev-parse", "HEAD").stdout.strip()
    return head if start and _past(top, start, head) else ""


def _work_seen(engine: Engine, tid, top, start: str, head: bool = True) -> list:
    """What the system sees at `top` that may be work past `start`, each with its lift: the trees and branches past it
    (`_past_the_start`), `top`'s HEAD past it (`_head_past`; `head`), a stash, tracked files changed. [] where none, and
    no HEAD past it — only then is `serves=[]` suggested. A suggestion's guard, never a bar: no scan sees every work (a
    clone linked to nothing), so a bar refuses the honest sender and stops no other; a false `serves=[]` is a false
    self-check (§16.9, 8). A refusal names no HEAD: the person's main tree at his own commit is never offered as the
    work (critic over f96cb2b, p9) — its HEAD past the start only withholds the suggestion."""
    there, at = _past_the_start(engine, tid, top, start), head and _head_past(top, start)
    return (there
            + ([f"`place={top}` (its HEAD, at {at[:12]})"] if at and not any(at[:12] in t for t in there) else [])
            + ([f"a stash at {top} (`git stash list`): commit it and name that commit"]
               if W.git(top, "rev-parse", "--verify", "-q", "refs/stash").returncode == 0 else [])
            + ([f"tracked files changed at {top}, not committed: {', '.join(ch[:10])}{', …' if len(ch) > 10 else ''}"]
               if (ch := _changed(top)) else []))


#: the place past the start a refusal names — the rest counted: every tree and branch of a repository of many streams,
#: listed, made one refusal 20,451 characters (12-10); git lists them to whoever needs the list
SEEN = 1


def _unnamed(engine: Engine, tid, top, why: str = "no commit of the work is named", offer: bool = True) -> str:
    """The refusal of a chat's DELIVER that names no commit past where its work started, before any write (§12.16
    (ii)): its lifts — commit on the work's branch where the mode works on one, or name the place or commit —, and
    what the system sees that may be the work (`_work_seen`); the report `serves=[]` suggested only where it sees none,
    and never over a commit its sender named that is not the start (`offer`): he named his work."""
    start, wb = past.start_of(engine, tid), work_branch(engine)
    there = _work_seen(engine, tid, top, start, head=False)
    return (f"NOT delivered — {why}: "
            + (f"commit it on `{wb}` and DELIVER again, or " if switches_branches(engine, tid) else "")
            + "name the work tree you committed in: place=<its path>, or the commit: place=<its id>"
            + (f". Past where the work started ({start[:12]}): " + "; ".join(there[:SEEN])
               + (f"; and {len(there) - SEEN} more" if len(there) > SEEN else "") if there else "")
            + (f". The work committed before the go stands in the start, and none of the checks the go ran over it "
               f"failed: an empty commit on `{wb}` delivers it, validated as any" if switches_branches(engine, tid)
               and _held_over_the_start(engine, tid, top, start)
               else "")
            + (". Every check of this node is in words: where its result is no file — an event observed, as a call "
               "held —, `serves=[]` on the DELIVER says its change serves none, and the start is delivered"
               if offer and start and not there and _decided_by_no_tree(engine, tid) and not _head_past(top, start)
               else "")
            + ". No validator was started")


def chat_place(engine: Engine, source, tid, named):
    """Where `source` performs `tid` in its own chat — the place it names (`named`), else its validator's directory, else
    the project's repository —, or a falsy answer: the git a chat's ACCEPT records the HEAD of and its DELIVER reads
    the commit it names in, or the work's branch (`_work_tip`)."""
    agents = default_agents()
    return performer(engine, agents, source, engine.graph.get_task(TaskId(str(tid))))[0] is None and (
        named or validator_workdir(engine, agents, tid) or repository(engine, agents))


def where_a_chats_work_stands(engine: Engine, node) -> Optional[tuple]:
    """(the git it is read in, its commit — '' where it has none) of the work a version being written over `node` is judged
    against, a chat's: what its place stands on, or its recorded start where that place, a checkout streams share, stands on
    no work of it; a goal not made yet, the repository its work goes in. None: a session's node, whose work starts where its
    container's base stands."""
    t = engine.graph.get_task(TaskId(str(node)))
    if t is not None and performed_in(engine, None, t) is not None:
        return None
    place = chat_place(engine, t.assignee if t is not None else None, node, None)
    if not (place and cheap_to_ask(place) and W.is_repo_top(place)):
        return str(place or ""), ""
    head, start = W.head(place) or "", past.start_of(engine, node)
    return str(place), start if start and start != head and not _past(place, start, head) else head


def _roots(repo, rev: str) -> set:
    """The root commits of `rev`'s history in the git at `repo` — empty where it does not hold `rev`."""
    return set(W.git(repo, "rev-list", "--max-parents=0", rev).stdout.split())


def _unrelated(engine: Engine, ex, place, commit: str) -> Optional[str]:
    """Why `commit`, read in the git at `place`, is no commit of the project's repository — the repository it recorded
    holds no such object, and it shares no root commit with what the project holds: that repository, its volume's
    imported commit, the deliveries its store keeps — or None. Any git holding a commit of the project delivers it, a
    plain clone too; an unrelated repository named by `place=` became the log's repository, its tree validated against
    this project's contract (critic over 4ac5e3a). A root is no condition of its own: an orphan branch of the
    repository — a channel showing a party its tasks, not the code (tr-10) — has none to share, and no truthful move
    gives it one. Nothing the project holds to compare with: admitted, the first delivery stands as its history."""
    rec = repository(engine, default_agents())
    rec = rec if rec and cheap_to_ask(rec) and W.is_repo_top(rec) else None
    if rec and W.git(rec, "cat-file", "-e", f"{commit}^{{commit}}").returncode == 0:
        return None
    known = ((_roots(rec, "HEAD") if rec else set())
             | (_roots(place, first) if (first := store.imported(engine)) else set())
             | store.roots(engine, ex))
    if not known or _roots(place, commit) & known:
        return None
    return (f"NOT delivered — commit {commit[:12]} at {place} shares no history with the project's repository"
            f"{f' {rec}' if rec else ''}, which does not hold it: deliver a commit of it, from a work tree or a clone "
            f"of it (`place=`){f', or fetch yours into it (`git -C {rec} fetch {place} <branch>`)' if rec else ''}. "
            f"No validator was started")


def not_its_repository(engine: Engine, place) -> Optional[str]:
    """Why the place a chat names for its DELIVER is no git it can deliver from — not a work tree's top with a commit
    — or None. Any git holding the commit delivers it, a plain clone as a linked worktree: the commit is
    taken into the project's store by its id once admitted, and read there, never in the place."""
    return None if W.is_repo_top(place) else f"{place} is not the top of a git work tree with a commit"


def _read_for_the_record(engine: Engine, place, main, tid, commit: str):
    """The call that records, once a chat's DELIVER of `commit` is accepted, what was read of its commits where the work
    is, before the move is sent: its range from where the work was taken (`past.range_at_delivery`) and each commit's
    change (`past.delivered`, read in the repository's main worktree `main`). A measure's record, never the delivery's
    refusal: what could not be read is not recorded."""
    try:
        kept = past.delivered(engine, main, tid, commit)
    except OSError:
        kept = None
    acts = [a for a in (past.range_at_delivery(engine, place, None, tid, commit), kept) if a]
    return lambda: [a() for a in acts]


def _its_version(engine: Engine, tid) -> tuple:
    """(the node, the execution its version's work is in), of one moment: git reads and its checks follow, and the keep comes
    after the move has landed."""
    with engine.graph.one_reading():
        return engine.graph.get_task(TaskId(str(tid))), execution_of(engine, None, tid)


def a_chats_delivery(engine: Engine, tid, top, rev: Optional[str], serves=None) -> tuple[Optional[dict], dict]:
    """(why a chat's DELIVER of `rev` — named by its sender: a place's HEAD or a commit id —, read in the git at `top`,
    a repository's top, is refused — the answer's fields — or None; what it delivers: `_recorded`, the act that `keep`s
    it once accepted, and what its answer says besides). Named nothing (`rev` None): the work's branch past the start
    (`_work_tip`), else refused, its lifts named (`_unnamed`). REFUSED ONLY ON WHAT ITS SENDER LIFTS, EVERY REFUSAL
    BEFORE ANY WRITE (§12.16 (ii)): the admission test reads the commit whole in the sender's git and writes nothing
    (`store.admit`); a system's failure is no refusal — its keep, the system's act once the DELIVER is accepted, is
    retried by the first reader (`store.held`). `serves`, the criteria its sender says its change serves: `[]` on a
    node no tree decides (`_decided_by_no_tree`) delivers the start, named or not: an event no tree holds is delivered
    on its sender's report, and what the system sees that may be work past the start is said beside it (`_work_seen`)."""
    place, start, (t, at) = top, past.start_of(engine, tid), _its_version(engine, tid)
    event = bool(start) and serves is not None and not serves and _decided_by_no_tree(engine, tid)
    if rev is None:
        if work := _work_tip(engine, tid, top):
            place, rev = work
        elif event:
            rev = start
        else:
            return {"refused": True, "error": _unnamed(engine, tid, top)}, {}
    try:
        tree, commit, left = W.read_head(place, rev)
    except W.NoCommit:
        return {"refused": True, "error": f"NOT delivered — {rev} is no commit of {place}: name one of the project's "
                                          f"repository, or the work tree it is committed in (`place=<its path>`). "
                                          f"No validator was started"}, {}
    except OSError as ex:
        return {"error": f"NOT delivered — the commit at {place} could not be recorded: {ex}"}, {}
    main = W.main_worktree(place)
    # …git reads that need nothing of each other, run together and judged in this order: what refuses, and what the
    # accepted DELIVER records — one after another, each a git started on its answer
    inner, why, no, ahead, records = past.at_once(
        lambda: W.nested(place, commit), lambda: store.shallow(place), lambda: _unrelated(engine, at, place, commit),
        lambda: _past(place, start, commit), lambda: _read_for_the_record(engine, place, main, tid, commit))
    if inner:        # …refused where its sender lifts it, not FAILed at the copy
        return {"error": f"NOT delivered — {W.nested_cause(inner)}"}, {}
    if why:     # …before its roots are judged: its boundary is one, shared with nothing
        return {"refused": True, "error": f"NOT delivered — {why}, and DELIVER again. No validator was started"}, {}
    if no:
        return {"refused": True, "error": no}, {}
    if not (ahead or event and commit == start):   # …the start validated FAILed true work (s21)
        return {"refused": True, "error": _unnamed(engine, tid, place, (
            f"{commit[:12]} is the commit the work started from" if commit == start else
            f"{commit[:12]} does not descend from {start[:12]}, the commit the work started from")
            + (f", and these stand uncommitted at {place}: {', '.join(left[:10])}{', …' if len(left) > 10 else ''}"
               if left else ""), offer=commit == start)}, {}
    red, again = _still_red_here(at, place, commit, _red_over_the_start(engine, t, place, start, commit))
    if red := list(dict.fromkeys(c.name for c, _ in red)):
        return {"refused": True, "error": _unnamed(engine, tid, place, (
            f"{commit[:12]} changes nothing of the tree the work started from ({start[:12]}), and over that tree the "
            f"go ran checks of {', '.join(red)} that did not hold"
            + (", nor do they on this host now: where what they lack lies outside the tree (a program, a service), the "
               "person's own install lifts it, and the DELIVER goes again" if again else
               ": an unchanged tree cannot pass them")))}, {}
    pack = None
    try:
        pack = store.admit(engine, at, commit, place)
    except store.Unreadable as ex:
        return {"refused": True, "error": f"NOT delivered — {ex}, and DELIVER again. No validator was started"}, {}
    except (OSError, subprocess.TimeoutExpired) as ex:   # …the system's own reading failed: no cause of the sender's
        engine.emit_info("delivery", f"{tid}: the admission read of {commit[:12]} failed on the system's side ({ex}): "
                                     f"admitted, its keep reads it again")
    got = {"_recorded": (tree, commit, main), "range": records,
           "keep": lambda: store.keep(engine, at, commit, place, place, pack=pack,
                                      then=lambda: past.record_ranges(engine, at, commit)),
           "drop": lambda: store.discard(pack)}
    said = [notice] if switches_branches(engine, tid) and (notice := not_the_work(engine, place, commit)) else []
    if not ahead and (seen := _work_seen(engine, tid, place, start)):
        said.append(f"delivered: the start {commit[:12]}, on your report that no change serves (`serves=[]`); the system "
                    f"sees what may be work past it, no part of this delivery: {'; '.join(seen)}")
    if said:
        got["notice"] = ". ".join(said)
    if left:
        got["not_delivered"] = (f"delivered: commit {commit[:12]}; not committed, so no part of it: "
                                f"{', '.join(left[:10])}{', …' if len(left) > 10 else ''}")
    return None, got


def _no_start(place) -> str:
    """What a chat's ACCEPT naming no place hears where no work's branch is the system's (a mode scope): no start is
    recorded — the checkout the streams share stands on no one's start, and its HEAD recorded as one refused the work
    committed in another tree, no move of its sender's correcting it (tr-9) —, as no DELIVER reads a HEAD by inference."""
    return (f"no start of this work was recorded: {place} is a checkout other streams share, and where your work "
            f"starts is yours to name — ACCEPT naming the work tree you commit in (`place=<its path>`) or the commit "
            f"your work starts from (`place=<its id>`) when it is offered again; until then its validator reads the "
            f"delivery with no start")


def _restarted(engine: Engine, tid, place, head: str) -> None:
    """The start of `tid`'s work moved to `head`, the commit its sender's ACCEPT named, where that does not descend from
    the start the record reads — a start recorded in another tree, which no work done here descends from (tr-9); one it
    descends from is a re-consent's own work, and the start stays."""
    if (start := past.start_of(engine, tid)) and start != head and not _past(place, start, head):
        past.moved_start(engine, tid, start, head, f"its sender's ACCEPT named {head[:12]}, which does not descend "
                                                   f"from {start[:12]}, the start recorded before it")


def at_a_chats_place(engine: Engine, source, tid, sig: str, named: Optional[str],
                     serves=None) -> tuple[Optional[dict], dict]:
    """What `signal` asks the place of a chat's move (`reports.SessionPlace` answers it for a session the system runs):
    (why it is refused — the answer's fields — or None; what is recorded, the acts that keep or drop it, what the answer
    says besides). `named`: the work tree, clone or commit id its sender names; `serves`, what its DELIVER says its change
    serves (`a_chats_delivery`). An ACCEPT records where the work starts,
    a DELIVER the commit it hands in; any other move asks the place nothing."""
    commit = named if named and re.fullmatch(r"[0-9a-fA-F]{7,40}", named) else None   # …read in the git the place stands in
    named, got = None if commit else named, {}
    if sig == "ACCEPT":
        if (place := chat_place(engine, source, tid, named)) and W.is_repo_top(place) and (
                head := W.git(place, "rev-parse", "--verify", "-q", f"{commit or 'HEAD'}^{{commit}}").stdout.strip()):
            if not (commit or named or switches_branches(engine, tid)):
                return None, {"say": _no_start(place)}
            # …where the work goes on the system's branch, it starts from that branch's tip once it exists: the person's
            # own commit between two takes was the start, and honest work on the branch could descend from it no way
            # (critic over 1d84a75: a part after his commit, a REOPEN after a PASS)
            if switches_branches(engine, tid) and not commit and (wb := W.git(
                    place, "rev-parse", "--verify", "-q", f"refs/heads/{work_branch(engine)}^{{commit}}").stdout.strip()):
                head = wb
            got["_recorded"] = (None, head, W.main_worktree(place))
            if commit or named:
                got["keep"], got["drop"] = lambda: _restarted(engine, tid, place, head), lambda: None
            if switches_branches(engine, tid) and (theirs := on_their_branch(engine, place)):
                got["say"] = theirs
        elif commit and place:
            return {"refused": True, "error": f"NOT accepted — {commit} is no commit of {place}: name the commit your "
                                              f"work starts from, or the work tree it is done in (`place=<its path>`)"}, {}
        # …a holder whose hands perform its node: the commit its place, made now, stands at, as the system's own ACCEPT
        elif (t := engine.graph.get_task(tid)) is not None and t.state == State.OFFERED and str(t.assignee) == str(source):
            try:
                start = consent_start(engine, default_agents(), t)
            except PlaceUnavailable as e:
                if (hands := hands_at(engine.graph, t)) is None or isinstance(e, AgentsRefused):
                    raise
                engine.place_down(e.place, str(e))
                return {"refused": True, "error": f"NOT accepted — {no_session_would_start(hands, str(e))}; or ACCEPT as you "
                                                  f"did once that place answers. Nothing was sent"}, {}
            if start:
                got["_recorded"] = (None, start["commit"], None)
        return None, got
    return _read_for_a_deliver(engine, tid, source, named, commit, serves) if sig == "DELIVER" else (None, {})


#: the states a node is worked in
IN_WORK = (State.EXECUTING, State.REWORKING)


def _read_for_a_deliver(engine: Engine, tid, source, named, commit, serves) -> tuple[Optional[dict], dict]:
    """(why a chat's DELIVER can hand nothing in — the answer's fields — or None; what it hands in, read in its git:
    `a_chats_delivery`). A place that cannot be read — none there, no git, gone since — holds back a new delivery and
    nothing else: the call may still repeat one that stands or is undecided (`Act.barred`). Out of the work the state's
    own refusal is the answer, and nothing is sent that was not read: the move that opens the work, landing meanwhile — an
    ACCEPT, a FAIL, a block's or a dispute's answer —, made it a delivery of no commit."""
    st = engine.graph.get_state(tid)
    if st is None or not (place := chat_place(engine, source, tid, named)):
        return None, {}
    taken = st in IN_WORK
    if not (taken or st in (State.VALIDATING, State.DONE)):      # …nothing is read before the work starts, or while it is held
        return engine.refusal_of(tid, Signal.DELIVER).as_dict(), {}
    try:
        refuse_lost(engine, None, tid)
        no, got = _handed_in(engine, tid, place, named, commit, serves)
    except RoleLost as ex:
        no, got = {"refused": True, "error": f"NOT delivered — {ex}. No validator was started"}, {}
    except (OSError, subprocess.SubprocessError) as ex:
        no, got = {"refused": True, "error": f"NOT delivered — {place} could not be read ({ex}): name the work tree or "
                                             f"the commit of your work (`place=`)"}, {}
    return no if taken or not no else engine.refusal_of(tid, Signal.DELIVER).as_dict(), got


def _handed_in(engine: Engine, tid, place, named, commit, serves) -> tuple[Optional[dict], dict]:
    """`a_chats_delivery` of what its sender names, or why `place` is none to deliver from."""
    if named and (no := not_its_repository(engine, named)):
        return {"refused": True, "error": f"NOT delivered — {no}"}, {}
    # …a directory inside a work tree delivers that tree's commit: no directory is validated as it stands
    top = W.git(place, "rev-parse", "--show-toplevel").stdout.strip() if not W.is_repo_top(place) else place
    if top and W.is_repo_top(top):
        return a_chats_delivery(engine, tid, top, commit or ("HEAD" if named else None), serves)
    # …refused, nothing written: accepted, no validator could read it and no verdict could ever come. Only a
    # project with no directory at all — a goal acted out in the world — delivers its report alone
    return {"refused": True,
            "error": f"NOT delivered — {place}, where this node's validator stands, is in no git work tree with a commit, "
                     f"and no validator reads a directory as it stands: commit your work in a repository and DELIVER again, "
                     f"or name the work tree it is committed in (`place=`)"}, {}


def back_to_their_branch(engine: Engine, tid) -> str:
    """The person's repository, left on the work's branch, moved back to the branch it stood on at the go by the
    system at its root's PASS — his act, as the go was (`onto_the_work`) —, and what the chat hears of it: where his
    tree stands and where the result is; where git refuses (his uncommitted files in the way), the switch left to it."""
    start = json.loads(engine.graph.setting(f"{past.CHAT_START}{tid}") or "{}")
    place = validator_workdir(engine, default_agents(), tid)
    if not (place and W.is_repo_top(place) and switches_branches(engine, tid)):
        return ""
    on = W.git(place, "symbolic-ref", "-q", "--short", "HEAD").stdout.strip()
    if on != work_branch(engine) or not (was := start.get("branch")) or was == on:
        return ""
    if not W.git(place, "switch", "-q", was).returncode:
        return (f"{place} stands on `{was}` again, as before the work: tell them the result is "
                f"`{accepted_branch(engine)}`")
    return (f"{place} still stands on `{on}`, and git did not switch it back: switch it to theirs, `git switch {was}`, "
            f"and tell them the result is `{accepted_branch(engine)}` (or tell them how, if they would rather do it)")


def not_the_work(engine: Engine, place, commit: str) -> str:
    """What a chat's DELIVER hears where the commit it recorded — what `place`, the registered top, stands on — is not
    on the work's branch: an agent working in a linked worktree on `work_branch` delivered the person's start commit,
    and its validator FAILed true work (critic over 354554c). A notice, never a refusal: the report may be true. A commit
    named by its id is told as named, never as what `place` stands on (critic over 1d84a75). Or ""."""
    wb = work_branch(engine)
    if (there := W.git(place, "rev-parse", "--verify", "-q", f"refs/heads/{wb}^{{commit}}").stdout.strip()) == commit:
        return ""
    if W.git(place, "rev-parse", "HEAD").stdout.strip() != commit:
        return (f"delivered: commit {commit[:12]}, named by its id, not the tip of `{wb}`"
                + (f" ({there[:12]}): if your work is there, DELIVER naming nothing" if there else "")
                + ". The validator reads this commit.")
    on = W.git(place, "symbolic-ref", "-q", "--short", "HEAD").stdout.strip()
    return (f"delivered: commit {commit[:12]}, what {place} stands on ({f'`{on}`' if on else 'a detached HEAD'}), not "
            f"`{wb}`" + (f", which stands at {there[:12]}: if your work is there, `git switch --detach {wb}` at {place} "
                         f"(a branch a linked worktree holds cannot be checked out twice — or remove that worktree "
                         f"first, then `git switch {wb}`), and deliver again" if there else "")
            + ". The validator reads this commit.")
