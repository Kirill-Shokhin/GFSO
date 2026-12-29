"""Work past the system: made in a repository a project works in while no node was taken there. Work before or outside
consent cannot be gated (§16.9 #11, §12.16), and opacity inside the protocol is a measurable defect (Cor. to Thm 11) —
so it is never refused, only measured, from records and never from what an agent says of itself.

One predicate for both catches (`at_work` over `spans`), by the moment: a change is attached to an obligation iff, when
it was made, a node attached to that repository was taken — held under a consented version (`taken`), a direction
taken for months as much as a leaf, whoever holds it —, over every project this server holds, open or only on disk (read
there without opening it). Attached: to the repository its ACCEPT recorded (`tools_llm.signal`, a chat's ACCEPT: the
repository it is performed in, by its main worktree, and its HEAD); an ACCEPT that recorded none, or one whose place
no longer stands — every one before that record — of a node its holder performs in their own chat (no role of the
system's roster) to each repository its project works in: the log's, its roles' workdirs, those the person installed
its witness in (`witness.installed` — their act, never what a call names), those a reading was taken in. A node a role
of the system performs reaches the person's repository only through the system's refs and landings, read by content.

- by the artifact (`past_the_system`): the commits on the person's lines — every worktree's HEAD and every branch but
  the system's — made by hand in the repository during the project: those git's reflogs record as committed, amended,
  cherry-picked, rebased, not merely moved to by a checkout, a reset, a merge or a pull. One made while a node attached
  there was taken is the obligation's — listed apart while that node is still taken (`in_work`). One made while none
  was is past the system unless its content is carried — its patch, or every path it changes as it leaves it, left by
  a commit outside its own history (a fold, a squash, an amend, a rebase's copy, a cherry-pick; setting a path back to
  what a commit it stands on left is a change) —: by the system's work (each chat delivery's own range as its DELIVER
  recorded it, what its places' deliveries and its landings recorded with what those reach — never a ref by its name
  alone, which any process can write under the system's), by what was made by hand while a node was taken there, or
  by a commit that existed before the project began. Compared by content, never by descent: this repository folds
  every branch before a push. A commit on those lines no record says was made here nor brought — only a transfer
  brings: a pull, a fetch or a clone a reflog records, never where a commit sits, as the person's own push puts their
  work on a remote's ref — (its worktree removed, its branch deleted, its entries expired before a reading saw them)
  is `undecided`: said apart, never counted and never dropped;
- by the moment (`witness`): a console's write to the repository while its own principal holds no node attached there,
  filed once as the project's record (`Engine.witnessed`) and said to the agent — the console's hook (`gfso.witness`)
  carries it, installed only by the person.

Everything the measure reads of git is kept in the project's record AS IT IS OBSERVED — how each commit was made or
brought, what the system's and the obligations' work held, the content of every carrier, each delivery's range at its
DELIVER —, so git's hygiene after (a worktree removed, a branch deleted, a reflog expired, `gc`) changes no reading
already taken: a reading only grows with new records. What git's records say is whoever works there's to rewrite (a
committer date set back, a reflog edited, work made and removed between two reads): the measure catches work kept
outside the system, not git's records forged. Who made a commit git's reflog does not record: a commit is attached
while any node is taken there, whoever holds it; the witness, which knows its console's principal, asks for that
principal's own."""
from __future__ import annotations

import bisect
import hashlib
import json
import math
import os
import re
import subprocess
import threading
import time
import weakref
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import NamedTuple

from gfso import store
from gfso.adapters import git as G
from gfso.adapters import worktrees as W
from gfso.adapters.storage.sqlite import peek_work
from gfso.engine.audit import on_current_version
from gfso.config import CALLER, DEFAULT_PROJECT, agent_id, agents_path, caller_id, db_path, unsigned
from gfso.core.graph.model import LANDED, root_of
from gfso.core.types import TERMINAL_STATES, Signal, TaskId
from gfso.places import cheap_to_ask
from gfso.roster import AgentRegistry
from gfso.witness import installed

#: the reflog actions that make a commit where they are logged; the rest move a ref to one that stood
MADE = re.compile(r"^(commit|cherry-pick|revert|am)\b|\((pick|squash|fixup|reword|edit|continue)\)")
#: the reflog actions that bring onto a ref commits made elsewhere
BROUGHT = re.compile(r"^(pull|fetch|clone)\b")
#: the person's own branches: every one but the system's (`_theirs` adds every worktree's HEAD)
THEIRS = ("--exclude=gfso/*", "--branches")
#: the most commits one read lists; `count` says how many there are
LISTED = 50
#: what the readings of a repository saw, per project (`_seen`): {from, made: {commit: when}, brought, held}
KEPT = "made-by-hand:"
#: the content of every carrier the readings of a repository saw, per project: {commit: [patch id, [[path, blob]]]}
CARRIED = "carried-by:"
#: how far git's history was walked for what stood before the window, per project and repository (`_walked`): {refs, since,
#: logged}; what that walk found is kept in `CARRIED`
WALKED = "walked-in:"
#: where a chat's work on a root taken at the go started: {branch the person stood on, the commit it started from}
CHAT_START = "chat_start:"
#: the system's record of each start its place recorded (`workspaces.place_start`), per node: {the ACCEPT's commit:
#: {said: '' or what it is, from: the later commit its work started at, where parts joined before it (`moved_start`)}}
PLACE_START = "place_start:"
#: a project's chat deliveries, each with its own range's content as it stood at its DELIVER (`delivered`)
DELIVERED = "past-delivered"
#: the repositories a project's readings were taken in: {common git directory: its main worktree}
READ_IN = "past-read-in"
#: a repository's last reading (`past_the_system`) with the digest of what it was made over: made again only where that
#: moved — kept in memory alone, a server's first read after its start walked git anew, 3.3 s of the page's first metrics
READING = "past-reading:"
#: (project, repository) → (what git says of it at its refs (`_Git`); the records the reading was made over; the reading;
#: its refs as `rev-parse` gave them, with the files they were read from (`_stamp`)): git is read when its refs moved,
#: and a node taken or delivered is applied over that — read anew at every span, the metrics of a project of 940 nodes
#: took 1.8 s after each move of it; asked of `rev-parse` at each read, a git process a page load whatever moved
_READ: dict = {}
_READING: dict = {}
#: every project this server holds: its engine where open, else its record's path (`ProjectRegistry.projects`, set by
#: the server)
OPEN = lambda: ()  # noqa: E731
#: a record's path → (its stamp, its work): a project on disk read once per write of it
_PEEKED: dict = {}
#: a commit → its change (`_changes`): what a commit changes is its id's to keep
_CHANGES: dict = {}
#: the states a consented version stands in (§12.1): its work, and the issuer's three waits on it — the log is read
#: across every move into or out of one
CONSENTED = frozenset({"EXECUTING", "REWORKING", "BLOCKED", "CHALLENGED", "VALIDATING"})
#: the actor of a witness a call signed by no one sent (`signin.BARE`, a console's hook with no name taken): it is
#: recorded, moving nothing, and never under the person's name
UNSIGNED = "unsigned"
SAY = ("GFSO: {repo} changed in {tool}, while you hold no node taken in it; the system recorded it as work past the "
       "system (project {project}). {then}")
#: what the writer may still do, by the state of the node it holds (`_then`): only a move that state admits to it (§12.4)
THEN = {"OFFERED": "{node} is offered to you, not consented: ACCEPT {node} if this work is for it, or stop.",
        "CHALLENGED": "{node} waits on the issuer's answer to your challenge, before consent: stop until it comes.",
        "CANCELLING": "{node} is being cancelled: this work is outside its contract — stop; CONFIRM_CANCEL reports "
                      "what is in flight.",
        "ESCALATED": "{node} is ESCALATED: the decision is the issuer's; this work is outside its contract and no move "
                     "of yours takes it in — stop.",
        "taken": "{node} is taken, but this repository is not where it is attached: stop.",
        None: "You hold no live node this work could be for: stop."}


def taken(state, consented: bool) -> bool:
    """Does a node in `state` hold a version consented and not settled — `consented`: its log says it was taken as it
    entered `state`? ACCEPT fixes the start of the obligation (§11.2) and consent stands for its version (§11.3,
    §12.11) through the issuer's waits on it — a block, a challenge, a delivery's validation, whose work its executor
    continues reaching a verdict through a new delivery (§11.3) — until the version is settled, withdrawn (CANCELLING)
    or replaced by one not consented (OFFERED), or the decision is the issuer's (ESCALATED). Each such state is entered
    only from consent but CHALLENGED, a CHALLENGE being sent before consent too (§11.3, §12.4): there the record decides.
    Every end is a logged move: a work state past its deadline is ended by the clock's timeout into ESCALATED, and the
    deadline does not cut VALIDATING — a delivery inside the contract has met it (§12.2)."""
    return state in CONSENTED and (consented or state != "CHALLENGED")


class _Git(NamedTuple):
    """What git says of a repository at `key` (its refs, the window's start) and no record of ours does: read once for
    them. `asked` and `reached`, `gone`, `histories` fill as the records ask (`_reach`, `_measured`, `_uncarried`)."""
    key: tuple
    made: dict              # {commit: when} its reflogs say was made by hand on the person's lines
    oldest: int | None      # …the first second those reflogs hold
    brought: set            # what a transfer brought in the window
    lines: list             # [(commit, its date)] on the person's lines
    stood: set              # every commit dated before the window, those a rebase replaced among them
    logged: set             # the commits its reflogs name
    asked: set              # the deliveries and landings found in it,
    placed: set             # …the commits those of the system's places reach,
    ranged: set             # …and those of a chat's, from where its node's work started
    gone: set               # the carriers the repository does not hold
    histories: dict         # {commit: every commit it stands on}


class Span(NamedTuple):
    """A node taken (`taken`), attached to a repository: from the second it was taken until the last second it was
    (None: taken now), and who holds it now."""
    repository: str
    node: str
    since: int
    until: int | None
    holder: str | None


def _git(repo, *args, input: str | None = None) -> str:
    r = G.run(repo, *args, timeout=120, input=input)
    if r.returncode:
        raise OSError(f"`git {args[0]}` could not read {repo}: {r.stderr.strip()[-300:]}")
    return r.stdout


def at_once(*calls) -> list:
    """What each of `calls` — git reads that need nothing of each other — answers, run together: one after another, a
    reading after a ref moved waited for each walk of the whole history in turn."""
    with ThreadPoolExecutor(len(calls), thread_name_prefix=threading.current_thread().name) as pool:
        return [f.result() for f in [pool.submit(c) for c in calls]]


def _lines(xs) -> str:
    return "".join(f"{x}\n" for x in xs)


def repository(path) -> str | None:
    """The repository `path` stands in, one name for all its worktrees (its common git directory); None for none."""
    if not (path and cheap_to_ask(path) and Path(path).is_dir()):
        return None
    if own := W.layout(path):
        return os.path.normcase(str(Path(own[1]).resolve()))
    r = W.git(path, "rev-parse", "--path-format=absolute", "--git-common-dir")
    return os.path.normcase(str(Path(r.stdout.strip()).resolve())) if r.returncode == 0 and r.stdout.strip() else None


def started(accepts, went=None) -> str:
    """The commit a node's work started from, across every version of it: for a root taken at the go, the go's record
    (`went`); else the first of its accepted ACCEPTs' recorded commits (`accepts`, oldest first). Never a later
    ACCEPT's: a re-ACCEPT after a revision (§12.10) records the HEAD of the work already committed, and the re-delivery
    of that identical artifact, which the re-consent costs, was refused as the start, its range in this record empty
    — a root taken at the go has no ACCEPT before it. So a REOPENed part re-delivers the commit that passed, the
    identical re-delivery too."""
    return went or next((c for c in accepts if c), "")


def start_of(engine, node) -> str:
    """`started` read off `engine`'s record of `node`."""
    return start_record(engine, node)[0]


def _first(engine, node) -> str:
    """`started` by the record alone: the go's for a root taken at it, else the commit the CURRENT take's first ACCEPT
    recorded — a take, the last run of accepted ACCEPTs one sender made from one place: a re-ASSIGN to another
    party, or the same holder's work moved from its hands' place to its chat, begins one of its own, whose work
    descends from no commit of the one before (a system's place commit read as a chat's start refused the chat's
    true work and showed others' as its change, critics over 85ac80cd, f221b643); a re-consent of the same holder
    continues it, its own work never its start — and a first ACCEPT that recorded none leaves none. In a mode scope a
    commit is a start only where its sender named it (`acts.move_of`) or the system's place recorded it (`PLACE_START`):
    the HEAD of a checkout the streams share, read off it for an ACCEPT naming nothing before that ACCEPT recorded none
    (tr-9), is no one's record — no work of its sender's descends from it, and once taken no move of his lifts a
    refusal over it (§12.16 (ii)) — so the take's first commit its sender vouched for starts it."""
    take = []
    for e in engine.audit_log(TaskId(str(node))):
        if e.signal == Signal.ACCEPT and not e.rejected:
            take = [*take, e] if take and (take[-1].source, take[-1].repository) == (e.source, e.repository) else [e]
    placed = json.loads(engine.graph.setting(f"{PLACE_START}{node}") or "{}")
    unvouched = lambda e: ":" not in (e.move or "") and e.commit not in placed and engine.scope_at(node) is not None
    return started((e.commit for e in [e for e in take if not (e.commit and unvouched(e))][:1]),
                   json.loads(engine.graph.setting(f"{CHAT_START}{node}") or "{}").get("head"))


def start_record(engine, node) -> tuple[str, str]:
    """(`start_of`, what the system said of that start, '' where it said nothing): where a place of its own was taken
    at that commit (`workspaces.place_start`), its record beside it — a place made over another start than the commit
    it was made at, or parts from outside the node it took in before its work began, the start then the commit after
    them (`moved_start`). An ACCEPT's reason is never read here: it is its sender's words, an executor's among them."""
    head = _first(engine, node)
    rec = head and json.loads(engine.graph.setting(f"{PLACE_START}{node}") or "{}").get(head) or {}
    return rec.get("from") or head, rec.get("said", "")


def range_at_delivery(engine, place, ex, node, commit: str):
    """The record of `commit`'s range from where `node`'s work was taken (`store.range_in`), read where the work is —
    `place`, where `ex` runs — before its DELIVER is sent, so it comes with the delivery and no reader waits for a keep;
    the call that keeps it once the DELIVER is accepted. None where it is not read: its keep and its validation read it
    in the project's store (`record_ranges`)."""
    if not (base := start_of(engine, node)):
        return None
    try:
        rows = store.range_in(place, ex, base, commit)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return lambda: store.keep_range(engine, base, commit, rows)


def record_ranges(engine, ex, commit: str) -> None:
    """The range of `commit` from where each node delivering it took its work (`start_of`), read in the project's store
    and recorded (`store.record_range`) for its readers (`serves_of`) where its DELIVER carried none
    (`range_at_delivery`): by its keep, once it is kept, and by its validation, which reads one the keep did not — a
    delivery before this record, a start moved since. The nodes are read off the log's DELIVERs of it; one not read is said, never the
    keep's failure."""
    for tid in dict.fromkeys(e.task_id for e in engine.audit_log()
                             if e.commit == commit and e.signal == Signal.DELIVER and not e.rejected):
        try:
            (base := start_of(engine, tid)) and store.record_range(engine, ex, base, commit)
        except (OSError, subprocess.TimeoutExpired) as e:
            engine.emit_info("delivery", f"{tid}: the commits {commit[:12]} adds to where its work was taken were "
                                         f"not read: {e}")


def serves_of(engine, node, commit: str = "") -> dict | None:
    """What `node`'s executor says its delivery serves — `commit`'s, else its last DELIVER's under the version that
    stands (never a tree a check before a delivery validates, no DELIVER's) —: {commit, serves: the names its DELIVER
    gave, [] where it named none, None where it did not say (a DELIVER logged before `serves`, or one that left it out:
    undecided), commits: those from where its work was taken (`start_of`) whose own `Serves:` trailer names a criterion
    of this contract (`its_criterion`), with those names}. A label its executor carries over the seam, shown to its readers as its words —
    never a verdict on a commit: which commits of a tree several nodes share are one node's is not decidable from a
    range, so none is ever said to serve nothing. `commits_unread` where no range is recorded yet. None with no DELIVER."""
    t = engine.graph.get_task(TaskId(str(node)))
    return with_its_commits(engine, t, said_to_serve(engine, node, commit), start_of(engine, node)) if t is not None else None


def said_to_serve(engine, node, commit: str = "") -> dict | None:
    """`serves_of` as the DELIVER alone says it: {commit, serves}, or None."""
    e = next((e for e in reversed(on_current_version(engine.audit_log(TaskId(str(node)))))
              if e.signal == Signal.DELIVER and (not commit or e.commit == commit)), None)
    return e and {"commit": e.commit, "serves": None if e.serves is None else list(e.serves)}


def with_its_commits(engine, task, said: dict | None, base: str) -> dict | None:
    """`said` (`said_to_serve`) with the commits from `base`, where the work was taken, whose trailers name a criterion of
    `task`'s version."""
    if not (said and said["commit"] and base):
        return said
    if (rows := store.commits(engine, base, said["commit"])) is None:
        return {**said, "commits_unread": f"no range from {base[:12]} to {said['commit'][:12]} is recorded yet: its DELIVER "
                                          f"carries it, else its validation reads it"}
    held = {c.name for c in task.spec.criteria}
    return {**said, "commits": [{"commit": sha, "subject": subject, "serves": own} for sha, subject, named in rows
                                if (own := [c for n in named if (c := its_criterion(n, str(task.id), held))])]}


def its_criterion(named: str, node: str, held) -> str | None:
    """The criterion of `node` (one of `held`) a `Serves:` trailer's value names — `<node>/<criterion>`, the node by its
    id or a dotted tail of it, else a bare `<criterion>` —, or None. A bare name is any node's of that name: in a tree
    two nodes share, each read the other's commits as its own; the node named reads them as one node's."""
    if named in held:                       # …a criterion's own name may hold `/`; a node id never does
        return named
    at, _, name = named.partition("/")
    return name if name in held and (at == node or node.endswith(f".{at}")) else None


def moved_start(engine, node, at: str, to: str, said: str) -> None:
    """`node`'s work starts at `to`, not at `at` where the system's place stood as it was taken: the system merged in
    between what it read no part of the node's own change (`workspaces._enter_workspace`). Only over a start the record
    reads as `at`; any other is kept."""
    if not (first := _first(engine, node)):
        return
    key = f"{PLACE_START}{node}"

    def _moved(get):
        rec = json.loads(get(key) or "{}")
        if ((rec.get(first) or {}).get("from") or first) != at:
            return {}
        return {key: json.dumps({**rec, first: {"said": said, "from": to}})}
    engine.graph.swap_settings(_moved)


def _work_of(x) -> dict:
    """{"name", "nodes": {node: (holder, state)}, "log": [(node, signal name, old state, new state, commit,
    repository, signer, unix time)] — its accepted ACCEPTs, DELIVERs and moves into or out of a state of `CONSENTED`,
    oldest first —, "landed": the commit its accepted result landed as or None, "delivered" (`DELIVERED`), "read_in"
    (`READ_IN`)} of one project: from its engine where open, else peeked at in its record (`peek_work`), never opened as
    a store, as building an engine starts its dispatcher."""
    if not isinstance(x, (str, os.PathLike)):
        return {**x.graph.kept("past_work", lambda: _engines_work(x)), **_readings_of(x)}
    stamp = tuple((st.st_mtime_ns, st.st_size) if (st := _stat(f)) else None for f in (x, f"{x}-wal"))
    if (hit := _PEEKED.get(x)) is None or hit[0] != stamp:
        got = peek_work(str(x), (DELIVERED, READ_IN), CONSENTED) or {
            "nodes": {}, "log": [], "landed": None, "kept": {}}
        mine = os.path.normcase(os.path.abspath(x)) == os.path.normcase(os.path.abspath(db_path()))
        _PEEKED[x] = hit = (stamp, {**got, "name": DEFAULT_PROJECT if mine else Path(x).stem,
                                    "log": [(*r[:-1], math.floor(datetime.fromisoformat(r[-1]).timestamp()))
                                            for r in got["log"]],
                                    "delivered": json.loads(got["kept"].get(DELIVERED) or "{}"),
                                    "read_in": json.loads(got["kept"].get(READ_IN) or "{}")})
    return hit[1]


def _engines_work(x) -> dict:
    """`_work_of` an open project, read off its engine — kept by its store until its next write."""
    named = lambda s: s and s.name                                                           # noqa: E731
    return {"name": x.project_name,
            "nodes": {str(t.id): (str(t.assignee), t.state.name) for t in x.all_tasks()},
            "log": [(str(e.task_id), e.signal.name, named(e.old_state), named(e.new_state), e.commit, e.repository,
                     e.source and str(e.source), math.floor(e.timestamp.timestamp())) for e in x.audit_log()
                    if not e.rejected and (e.signal in (Signal.ACCEPT, Signal.DELIVER)
                                           or {named(e.old_state), named(e.new_state)} & CONSENTED)],
            "landed": json.loads(x.graph.setting(LANDED) or "{}").get("sha")}


def _readings_of(x) -> dict:
    """{"delivered", "read_in"} of an open project, read at each ask: its readings are no derivation of the graph's
    (`sqlite.ASIDE`), so a reading kept with it would stand over their next write."""
    return {f: json.loads(x.graph.setting(key, readings=True) or "{}") for f, key in (("delivered", DELIVERED),
                                                                                     ("read_in", READ_IN))}


def _stat(f):
    try:
        return os.stat(f)
    except OSError:
        return None


def _works(engine, roster: dict) -> list[dict]:
    """The work of every project this server holds, the asking one's from its engine, each with the places it is said to
    work in (`said`): where the person installed its witness and its roles' workdirs — the installation's two files
    read once, not at each project."""
    hooks, works = installed(), [_work_of(x) for x in (engine, *(x for x in OPEN() if x is not engine))]
    return [{**w, "said": hooks.get(w["name"], []) + [c["workdir"] for c in roster.values()
                                                      if c.get("project") == w["name"] and c.get("workdir")]} for w in works]


class _Repositories(dict):
    """{path: the repository it stands in (`repository`)}, each path asked of git once in a reading: asked at every span
    and every delivery the log holds, the metrics of a project of 940 nodes ran git 236 times — 6 s unloaded."""

    def __missing__(self, path):
        self[path] = k = repository(path)
        return k


def _works_in(w, named: _Repositories) -> dict:
    """{repository: a place in it, its main worktree where a reading knew it} one project's work `w` works in: what its
    log names (a chat's ACCEPT and DELIVER), its roles' workdirs — where a place of the system's is cut from and a container's result lands —, where
    the person installed its witness, and where its readings were taken — a linked worktree removed leaves them its
    repository's. `named`: the repositories already asked of git in this reading."""
    paths = [row[5] for row in w["log"] if row[5]] + w["said"]
    read_in = {k: top for k, top in w["read_in"].items() if named[top] == k}
    out = {}
    for p in dict.fromkeys(paths):
        if (k := named[p]) and k not in out and k not in read_in and W.is_repo_top(p):
            out[k] = p
    return {**read_in, **out}


def spans(engine, agents) -> list[Span]:
    """Every node taken, over every project held here (`_spans`)."""
    roster = agents.list()
    return _spans(_works(engine, roster), roster, _Repositories())


def _spans(works, roster: dict, named: _Repositories) -> list[Span]:
    """Every node taken (`taken`), over every project held here, with each repository it is attached to (the module
    says which): from the move that took it to the move that ended it, read from its project's log; still taken, held
    by whom its project says now — every boundary a logged move, none read from a clock."""
    out = []
    for w in works:
        where = []                           # …read of git once a span is attached by it: most projects' never are
        opened, accepted, consented = {}, {}, {}

        def _attached(node, since, taken_by, until, holder):
            r, signer = taken_by
            k = r and named[r]
            if not k and not (signer and roster.get(signer)) and not where:
                where.extend(_works_in(w, named))
            keys = [k] if k else [] if signer and roster.get(signer) else where
            return [Span(k, node, since, until, holder) for k in keys if k]
        for node, s, old, new, _, r, signer, at in w["log"]:
            if s == "ACCEPT":
                accepted[node] = (r, signer)
            if new is None or new == old:
                continue
            consented[node] = taken(new, consented.get(node, False))
            if consented[node] and node not in opened:
                opened[node] = (at, accepted.get(node, (None, None)))
            elif not consented[node] and node in opened:
                out += _attached(node, *opened.pop(node), at, None)
        for node, (holder, state) in w["nodes"].items():
            if taken(state, node in opened):
                since, taken_by = opened.pop(node, (0, accepted.get(node, (None, holder))))
                out += _attached(node, since, taken_by, None, holder)
    return out


def at_work(spans_, repository_key: str, at: int, holders=None) -> list[Span]:
    """The one predicate: the spans attached to the repository that held the second `at` — of a holder in `holders`
    where named. A change made when it is empty is attached to no obligation. Both ends' seconds are in: git keeps its
    clock by whole seconds, and an agent's `commit` and the DELIVER after it fall in one."""
    return [s for s in spans_ if s.repository == repository_key and s.since <= at and (s.until is None or at <= s.until)
            and (holders is None or s.holder in holders)]


class _Taken:
    """`at_work` of one repository's spans, asked of many seconds: whether any span held the second, by their union kept
    as disjoint intervals in order, and `still_since`, the first second a span taken still now held from. Each second
    asked over every span, a metrics read after each move took 0.23 s on the development graph (measured 2026-12-05)."""

    def __init__(self, spans):
        self.starts, self.ends = [], []
        for since, until in sorted((s.since, math.inf if s.until is None else s.until) for s in spans):
            if self.ends and since <= self.ends[-1]:
                self.ends[-1] = max(self.ends[-1], until)
            else:
                self.starts.append(since)
                self.ends.append(until)
        self.still_since = min((s.since for s in spans if s.until is None), default=math.inf)

    def __call__(self, at: int) -> bool:
        i = bisect.bisect_right(self.starts, at) - 1
        return i >= 0 and at <= self.ends[i]


def delivered(engine, place, node: str, commit: str):
    """A chat's DELIVER of `commit` in `place`: its own range — from where its node's work started (`start_of`), else
    the commit alone — with each commit's change, as it stands now (a rework, an amend or git's `gc` after it leaves what
    was delivered). Read before the DELIVER is sent, so nothing waits after it; the call it returns keeps it in the
    project's record once the DELIVER is accepted."""
    if not (k := repository(place)):
        return lambda: None
    head = start_of(engine, node)
    shas = _git(place, "rev-list", "--no-merges", commit,
                *([f"^{head}"] if head and _there(place, [head]) else ["-1"])).split()
    got = {"repository": k, "changes": _dumped(_changes(place, shas))}
    return lambda: engine.graph.store_setting(DELIVERED, json.dumps(
        {**json.loads(engine.graph.setting(DELIVERED, readings=True) or "{}"), commit: got}), readings=True)


def _deliveries(works, key: str, named: _Repositories) -> tuple:
    """(the commits of the chat deliveries into the repository `key` their DELIVER recorded, over every project held
    here; their content; [(delivered commit, where its node's work started by its ACCEPTs (`started`) or None)] of
    those delivered before that record — in `key`, or in a place that no longer stands —; [the commits the deliveries
    made in places of the system's and the landings recorded])."""
    held, content, live, places = set(), {}, [], []
    for w in works:
        heads, places = {}, places + ([w["landed"]] if w["landed"] else [])
        for node, s, _, _, c, r, _, _ in w["log"]:
            if not c:
                continue
            if s == "ACCEPT" and r:
                heads.setdefault(node, []).append(c)
            elif s == "DELIVER" and not r:
                places.append(c)
            elif s == "DELIVER" and (d := w["delivered"].get(c)) is not None:
                if d["repository"] == key:
                    held |= d["changes"].keys()
                    content.update(_loaded(d["changes"]))
            elif s == "DELIVER" and named[r] in (key, None):
                live.append((c, started(heads.get(node, ())) or None))
    return held, content, live, places


def past_the_system(engine, agents) -> list[dict]:
    """[{repository, count, commits: the newest `LISTED`, in_work, undecided?, read_from?}] per repository this project
    works in; [] where it works in none. The window is the project's: from its log's first entry to its root's
    settling, open while it is not settled; `read_from` where the record of the repository's hand-made commits begins
    later; `undecided` ({count, commits}) the commits no record decides."""
    log = [e for e in engine.audit_log() if not e.rejected]
    if not log:
        return []
    root = root_of(engine.all_tasks())
    # …by whole seconds, as the reflog keeps its clock: a commit in the second the project began or ended is in it
    window = (math.floor(log[0].timestamp.timestamp()),
              math.ceil(log[-1].timestamp.timestamp()) if root is not None and root.state in TERMINAL_STATES else None)
    roster = agents.list()
    named, works = _Repositories(), _works(engine, roster)
    taken = _spans(works, roster, named)
    read_in = works[0]["read_in"]
    repos = {k: p if read_in.get(k) == p else W.main_worktree(p) for k, p in _works_in(works[0], named).items()}
    if repos.items() - read_in.items():
        engine.graph.store_setting(READ_IN, json.dumps({**read_in, **repos}), readings=True)
    out = []
    for k, path in repos.items():
        delivered_ = _deliveries(works, k, named)
        mine = tuple(s for s in taken if s.repository == k)
        try:
            stamp, hit = _stamp(k), _READ.get((engine.project_name, k))
            refs = hit[3][1] if hit and hit[3][0] == stamp else _git(path, "rev-parse", *_theirs(k), "--all")
            at = (refs, window[0])
            key = (at, window, tuple(sorted(delivered_[0])), tuple(delivered_[2]), tuple(delivered_[3]), mine)
            with _READING.setdefault((engine.project_name, k), threading.Lock()):    # …one reading, its askers waiting for it
                git, over, got, _ = _READ.get((engine.project_name, k), (None, None, None, None))
                if over != key:
                    digest = hashlib.sha256(repr(key).encode()).hexdigest()
                    if (kept := json.loads(engine.graph.setting(READING + k, readings=True) or "{}")).get("over") == digest:
                        got = kept["got"]                   # …as a server before this one read it over the same
                    else:
                        fresh = git if git and git.key == at else _asked(path, k, at, git or _walked(engine, k))
                        got = _measured(engine, k, path, window, delivered_, mine, fresh)
                        if fresh is not git and (git is None or git.logged != fresh.logged):  # …once what it found is kept
                            engine.graph.store_setting(WALKED + k, json.dumps(
                                {"refs": at[0], "since": at[1], "logged": sorted(fresh.logged)}), readings=True)
                        engine.graph.store_setting(READING + k, json.dumps(
                            {"over": digest, "got": got, "at": math.floor(time.time())}), readings=True)
                        git = fresh
                _READ[engine.project_name, k] = (git, key, got, (stamp, refs))
        except OSError:
            continue                    # …a repository git cannot read now has no reading, not a zero
        out.append({"repository": path, **got})
    return out


#: how a reading for the page is made (`served`): off the request path, in a thread of its own
REFRESH = lambda read: threading.Thread(target=read, daemon=True, name="past-reading").start()  # noqa: E731
#: engine → {"over": what its last reading was made over (`_over`), "out": that reading, "busy": one is being made}
_SERVED = weakref.WeakKeyDictionary()
_SERVING = threading.Lock()


def served(engine, agents) -> list[dict]:
    """`past_the_system` as the doors serve it: the last reading made, AT ONCE, each repository's with `read_at` — the
    second it was made at —, and a new one made off the request path (`REFRESH`) where what it rests on moved since —
    a ref of a repository it read, a write of a project held here, the roster, the witness's installations. A reading
    after each ref moved — every 20 s or so where agents commit — held the page 1–3 s on git's whole history. With none
    made by this server, the one its store kept; with none kept, each repository it works in `count: None`: not read
    yet, never a zero."""
    over = _over(engine, agents)
    with _SERVING:
        rec = _SERVED.setdefault(engine, {"over": None, "out": None, "busy": False})
        start = rec["over"] != over and not rec["busy"]
        rec["busy"] |= start
    if start:
        REFRESH(lambda: _refresh(engine, agents, rec))
    return rec["out"] if rec["out"] is not None else _kept_reading(engine)


#: the feed's kind for a reading that answers otherwise than the one served before it (`_refresh`)
PAST_READ = "past_read"


def _refresh(engine, agents, rec) -> None:
    """A reading made for `served`, over what it rests on as it began: a move while it is made is read by the next. One
    that answers otherwise than the reading served before it is said on the feed (`PAST_READ`): a page reads metrics
    on the feed's events, and an agent after its own commit was served the count before it until something else moved."""
    try:
        over, at = _over(engine, agents), math.floor(time.time())
        got = past_the_system(engine, agents)
        bare = lambda xs: [{k: v for k, v in x.items() if k != "read_at"} for x in xs]     # noqa: E731
        was = bare(rec["out"] if rec["out"] is not None else _kept_reading(engine))
        with _SERVING:
            rec["over"], rec["out"] = over, [{**x, "read_at": at} for x in got]
        if bare(got) != was:
            engine.emit_info(PAST_READ, "work past the system read anew: " + "; ".join(
                f"{x['repository']}: {x['count']}" for x in got))
    finally:
        with _SERVING:
            rec["busy"] = False


def _over(engine, agents) -> tuple:
    """What a reading of `engine`'s project rests on that a read can tell without git: the files its repositories'
    refs are written in (`_stamp`), every project held here as written (a write of its store, its file), the roster
    and the witness's installations."""
    # …its graph's writes, and a delivery's range kept beside them (`delivered`), which is no write of the graph's
    held = [(x.graph.kept("past_written", object), hash(x.graph.setting(DELIVERED, readings=True)))
            if not isinstance(x, (str, os.PathLike)) else
            tuple((st.st_mtime_ns, st.st_size) if (st := _stat(f)) else None for f in (x, f"{x}-wal"))
            for x in (engine, *OPEN())]
    repos = json.loads(engine.graph.setting(READ_IN, readings=True) or "{}")
    return (tuple(held), tuple((k, _stamp(k)) for k in repos), json.dumps(agents.list(), sort_keys=True, default=str),
            json.dumps(installed(), sort_keys=True, default=str))


def _kept_reading(engine) -> list[dict]:
    """The readings `engine`'s store kept of each repository it was read in, a server before this one's; `count: None`
    where none was kept."""
    out = []
    for k, path in json.loads(engine.graph.setting(READ_IN, readings=True) or "{}").items():
        kept = json.loads(engine.graph.setting(READING + k, readings=True) or "{}")
        out.append({"repository": path, **(kept.get("got") or {"count": None, "commits": [], "in_work": []}),
                    "read_at": kept.get("at")})
    return out


def _measured(engine, k, repo, window, delivered_, taken, git: _Git) -> dict:
    since, until = window
    inside = lambda t: since <= t and (until is None or t <= until)                         # noqa: E731
    held_now, content, live, places = delivered_
    rec, made, brought, start = _seen(engine, k, git, since)
    # …the commits on the person's lines in the window: made here when its record says, else — no record made it nor
    # brought it — at the date git gave it, undecided
    when = {c: made.get(c, t) for c, t in git.lines if c in made or c not in brought}
    left = [c for c, t in when.items() if inside(t)]
    at = _Taken(taken)
    # …what the system made and what was made while a node was taken there, the record's as much as git's
    held = set(rec["held"]) | held_now | {c for c, t in {**when, **made}.items() if inside(t) and at(t)}
    _reach(repo, git, since, places, live)
    held |= (git.placed - made.keys()) | git.ranged
    # …and every commit that stood before the project began, those a rebase replaced among them
    stood = git.stood - {c for c, t in made.items() if t >= since}
    carried = _loaded(json.loads(engine.graph.setting(CARRIED + k, readings=True) or "{}"))
    ask = [c for c in held | stood if c not in carried and c not in git.gone]
    new = _there(repo, ask)
    git.gone.update(set(ask) - set(new))
    if new:
        carried.update(_changes(repo, new))
        # …over what another server on this store kept meanwhile: its walk is recorded (`WALKED`) as found in here
        engine.graph.swap_settings(lambda get: {CARRIED + k: json.dumps(
            {**json.loads(get(CARRIED + k) or "{}"), **_dumped(_changes(repo, new))})}, readings=True)
    if not held <= set(rec["held"]):
        engine.graph.store_setting(KEPT + k, json.dumps({**rec, "held": sorted(held | set(rec["held"]))}),
                                   readings=True)
    rest = _uncarried(repo, [c for c in left if not at(when[c]) and c not in held], {**carried, **content}, git.histories)
    past, undecided = sorted((c for c in rest if c in made), key=made.get, reverse=True), [c for c in rest
                                                                                           if c not in made]
    return {"count": len(past), "commits": past[:LISTED],
            "in_work": [c for c in left if c in made and when[c] >= at.still_since],
            **({"undecided": {"count": len(undecided), "commits": undecided[:LISTED]}} if undecided else {}),
            **({"read_from": start} if start > since else {})}


def _stamp(k) -> tuple:
    """The files the refs of the repository `k` (its common git directory) are written in — its HEAD and every linked
    worktree's, its loose refs, packed or in a reftable —, each by its identity, size and time: git moves a ref by
    writing a new file in place of the old, so any ref moved changes this, and while it stands `rev-parse` says what it
    said."""
    common, files = Path(k), [Path(k, "HEAD"), Path(k, "packed-refs")]
    linked = [d for d in (common / "worktrees").iterdir() if d.is_dir()] if (common / "worktrees").is_dir() else []
    for top in (common / "refs", common / "reftable", *(d / s for d in linked for s in ("refs", "reftable"))):
        files += [Path(d, f) for d, _, fs in os.walk(top) for f in fs]
    files += [d / "HEAD" for d in linked]
    return tuple((str(f), st.st_ino, st.st_size, st.st_mtime_ns) for f in files if (st := _stat(f)))


def _theirs(k) -> tuple:
    """The person's own lines in the repository `k` (its common git directory): every worktree's HEAD — HEAD is each
    worktree's own, and a commit made on a linked one is logged in its HEAD's reflog alone — and their branches."""
    linked = Path(k) / "worktrees"
    ids = sorted(d.name for d in linked.iterdir() if (d / "HEAD").is_file()) if linked.is_dir() else []
    return ("HEAD", "main-worktree/HEAD", *(f"worktrees/{i}/HEAD" for i in ids), *THEIRS)


def _there(repo, shas) -> list:
    """Of `shas`, the commits the repository holds now."""
    if not (shas := [s for s in dict.fromkeys(shas) if s]):
        return []
    return [ln.split()[0] for ln in _git(repo, "cat-file", "--batch-check", input=_lines(shas)).splitlines()
            if ln.split()[1:2] == ["commit"]]


def _uncarried(repo, shas, by: dict, histories: dict) -> list:
    """Of `shas`, those whose change no commit of `by` ({commit: its change}) carries: neither its patch nor every
    path's result — that one left by a commit outside its own history: a copy (a fold, a squash, a rebase's) replaces
    what it copies, while a commit that stands on one and sets a path back to what it left makes a change."""
    ours, left = _changes(repo, shas), {}
    for c, (_, q) in by.items():
        for x in q:
            left.setdefault(x, set()).add(c)
    patches = {p for p, _ in by.values()} - {None}

    def _carried(c):
        q = ours[c][1]
        if not q <= left.keys():
            return False
        if c not in histories:
            histories[c] = set(_git(repo, "rev-list", c).split())
        return all(left[x] - histories[c] for x in q)
    return [c for c in shas if ours[c][0] not in patches and not _carried(c)]


def _reach(repo, git: _Git, since, places, live) -> None:
    """Fill `git` with what the deliveries made in places of the system's and the landings (`places`) reach in the window
    and the ranges of a chat's (`live`, `_deliveries`): each one asked of git once, its history being its id's to keep."""
    ask = [c for c in {*places, *(c for c, _ in live)} - git.asked if c not in git.gone]
    here = set(_there(repo, ask))
    git.gone.update(set(ask) - here)
    if there := here & set(places):
        git.placed.update(_git(repo, "rev-list", "--no-merges", f"--max-age={since}", "--stdin",
                               input=_lines(there)).split())
        git.asked.update(there)
    for c, h in live:
        if (c, h) not in git.asked and c not in git.gone:
            git.ranged.update(_git(repo, "rev-list", "--no-merges", c, *([f"^{h}"] if _there(repo, [h]) else ["-1"])).split())
            git.asked.add((c, h))


def _walked(engine, k) -> _Git | None:
    """The reading a server before this one left (`WALKED`), as `_asked` continues it; None where none is kept."""
    if not (rec := json.loads(engine.graph.setting(WALKED + k, readings=True) or "null")):
        return None
    return _Git((rec["refs"], rec["since"]), {}, None, set(), [], set(), set(rec["logged"]), set(), set(), set(), set(), {})


def _asked(repo, k, at, before: _Git | None) -> _Git:
    """What git says of the repository `k` at `at`. Of the commits that stood before the window only what its reflogs
    name since `before` is walked: the walk over all of them was 1.2 s of 1.8 after each commit of anyone's."""
    since = at[1]
    before = before if before and before.key[1] == since else None
    theirs = _theirs(k)
    made, oldest, moves, mine = {}, None, {}, set(theirs)
    reflogs, history = at_once(lambda: _git(repo, "log", "-g", "--date=unix", "--format=%gD %H %gs", *theirs, "--all"),
                               lambda: _git(repo, "log", "--no-merges", "--format=%H %ct", *theirs))
    for line in reflogs.splitlines():
        ref, sha, what = (line.split(" ", 2) + ["", ""])[:3]
        if t := re.search(r"^(.+)@\{(\d+)\}$", ref):
            name, at_ = t[1], int(t[2])
            if name in mine or name.startswith("refs/heads/") and not name.startswith("refs/heads/gfso/"):
                oldest = min(oldest or at_, at_)
                if MADE.search(what):
                    made.setdefault(sha, at_)
            moves.setdefault(name, {}).setdefault((at_, sha), bool(BROUGHT.search(what)))
    brought = set()
    for line in moves.values():
        line = list(line.items())                                     # …newest first: an entry's old value is the next's
        for ((t, sha), transfer), ((_, was), _) in zip(line, [*line[1:], ((0, None), False)]):
            if transfer and t >= since:
                brought |= set(_git(repo, "rev-list", "--no-merges", f"--max-age={since}", sha,
                                    *([f"^{was}"] if was else [])).split())
    lines = [(c, int(t)) for c, t in (ln.split() for ln in history.splitlines())]
    logged, stood = {sha for m in moves.values() for _, sha in m}, {c for c, t in lines if t < since}
    if before is None:
        stood |= set(_git(repo, "rev-list", "--no-merges", "--reflog", f"--min-age={since - 1}", *theirs).split())
    else:
        stood |= before.stood
        if new := logged - before.logged:
            stood |= set(_git(repo, "rev-list", "--no-merges", f"--min-age={since - 1}", "--ignore-missing", "--stdin",
                              input=_lines([*new, *(f"^{c}" for c in before.key[0].split() if c in before.logged)])
                              ).split())
    return _Git(at, made, oldest, brought, lines, stood, logged, set(), *((before.placed, before.ranged) if before else
                                                                          (set(), set())), set(), {})


def _seen(engine, k, git: _Git, since) -> tuple[dict, dict, set, int]:
    """(the record; {commit: when} made by hand in the repository — git's reflogs of the person's lines —; {commit}
    brought in the window by a pull, a fetch or a clone onto any ref — what the ref did not reach before, all it
    reaches where the transfer first wrote it, a push excluded; the time the record begins), each the record's as much as git's: what a reading saw stays seen once git forgets it."""
    rec = {"from": None, "made": {}, "brought": [], "held": [],
           **json.loads(engine.graph.setting(KEPT + k, readings=True) or "{}")}
    start = min((x for x in (rec["from"], git.oldest) if x is not None), default=since)
    keep = {c: t for c, t in git.made.items() if t >= since}
    if not (keep.keys() <= rec["made"].keys() and git.brought <= set(rec["brought"])) or rec["from"] != start:
        rec = {**rec, "from": start, "made": {**rec["made"], **keep},
               "brought": sorted(git.brought | set(rec["brought"]))}
        engine.graph.store_setting(KEPT + k, json.dumps(rec), readings=True)
    return rec, {**git.made, **rec["made"]}, git.brought | set(rec["brought"]), start


def _dumped(changes: dict) -> dict:
    return {c: [p, sorted(q)] for c, (p, q) in changes.items()}


def _loaded(kept: dict) -> dict:
    return {c: (p, frozenset(map(tuple, q))) for c, (p, q) in kept.items()}


def _changes(repo, shas) -> dict:
    """{commit: (its patch id, {(path, the blob it leaves there)})} — the change each commit makes, asked of git once
    per commit."""
    if new := [s for s in dict.fromkeys(shas) if s not in _CHANGES]:
        lines = _lines(new)
        paths, sha = {s: set() for s in new}, None
        raw, shown = at_once(
            lambda: _git(repo, "log", "--no-walk=unsorted", "--stdin", "--format=commit %H", "--raw", "--no-renames", "-r",
                         "--no-abbrev", input=lines),
            lambda: _git(repo, "log", "-p", "--no-walk=unsorted", "--no-ext-diff", "--no-textconv", "--no-color", "--stdin",
                         input=lines))
        for ln in raw.splitlines():
            if ln.startswith("commit "):
                sha = ln.split()[1]
            elif ln.startswith(":") and "\t" in ln:
                paths[sha].add((ln.split("\t", 1)[1], ln.split()[3]))
        patch = {s: p for p, s in (ln.split() for ln in _git(repo, "patch-id", "--stable", input=shown).splitlines())}
        _CHANGES.update({s: (patch.get(s), frozenset(q)) for s, q in paths.items()})
    return {s: _CHANGES[s] for s in shas}


def witness(engine, repository_path: str, tool: str = "", paths=(), key: str = "") -> dict:
    """A console's write to `repository_path` while its own principal holds no node attached there (`at_work`):
    recorded once per write (`key`, its fingerprint: overlapping calls see one write) as the project's own
    (`Engine.witnessed`), and the line its agent is told — {} where it holds one, or the project has no root or has
    settled (a finished project's repository is no longer its own). What the call names binds nothing: it is answered by
    the records of that repository."""
    root = root_of(engine.all_tasks())
    k = repository(repository_path)
    if root is None or root.state in TERMINAL_STATES or k is None:
        return {}
    p = CALLER.get()
    taken_, me = spans(engine, AgentRegistry(agents_path())), {p.name, *p.signs_as} if p is not None else {agent_id()}
    if at_work(taken_, k, math.floor(time.time()), me):
        return {}
    if not key or all(r.get("key") != key for r in engine.witnessed_writes()):
        paths = [str(p) for p in paths or ()]
        engine.witnessed(f"{repository_path} changed in {tool or 'a tool call'} with no node of its signer taken "
                         f"there: {len(paths)} path(s): " + ", ".join(paths[:10]) + (" …" if len(paths) > 10 else ""),
                         caller_id() if unsigned() is None else UNSIGNED, key)
    return {"say": SAY.format(repo=repository_path, tool=tool or "a tool call", project=engine.project_name,
                              then=_then(engine, me))}


def _then(engine, me) -> str:
    """What the writer may still do (`THEN`), by the logged state of the node of this project it holds that admits the
    most: one offered to it — ACCEPT, the one way into consented work (§12.4) —, else one whose answer is the issuer's —
    a challenge before consent, a closing, the decision (ESCALATED) —, else one taken, which this repository is not
    attached to."""
    def _kind(t):
        s = t.state.name
        # …a challenge before consent: the move into it was made from the offer
        if s in ("OFFERED", "CANCELLING", "ESCALATED") or s == "CHALLENGED" and next(
                (e.old_state.name for e in reversed(engine.audit_log(t.id)) if not e.rejected and e.new_state == t.state),
                None) == "OFFERED":
            return s
        return "taken" if s in CONSENTED else None
    held = sorted(((k, t) for t in engine.all_tasks() if str(t.assignee) in me and (k := _kind(t))),
                  key=lambda x: list(THEN).index(x[0]))
    k, t = held[0] if held else (None, None)
    return THEN[k].format(node=t and t.id)
