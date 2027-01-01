"""The contracts an embedder implements: storage, agents, clock, runner, LLM.

Declared here so the core can be complete without any of them being real. Each carries what a
MISSING implementation costs — a degraded feature, or a voided guarantee — because "optional" and
"optional and it still holds" are different claims.
"""
from __future__ import annotations

import contextlib
import hashlib
import os
import queue
import re
import subprocess
import sys
import threading
import time
import uuid
from abc import ABC, abstractmethod
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import Callable, Optional

from .primitives import (
    TaskId, AgentId, Task, CheckResult, Recommendation,
    DispatchPayload, SignalData, DepEdge, Spec,
)
from gfso import config as _config
from gfso.config import PIPELINE_PAGE, USAGE_PAGE

_ONE_SWAP = threading.RLock()   # …the default `swap_settings`'s: one process


class StoragePort(ABC):
    """The persistence contract, split explicitly (the embedder's contract):

    MANDATORY CORE (abstract — an adapter cannot exist without them): task/child reads+writes,
    dep edges, check-result cache, AND the append-only signal log (`append_audit`/`load_audit`).
    The log is core, not an extension: the Thm 11/Inv-7 guarantee `state = fold(log)` is CONDITIONED
    on log completeness — an adapter that silently drops entries voids the guarantee, so silence
    is not an option. An adapter whose MEDIUM is ephemeral (in-memory) still implements the log
    honestly for its lifetime; an adapter that consciously chooses not to persist it is a
    DECLARED degraded mode (no Thm 11-over-restart, no replay) — declared in ITS code, never
    defaulted here.

    OPTIONAL EXTENSIONS (defaults below): critique / deliver-result / exec-verdict / pipeline
    records. Missing ones degrade individual features (named in each docstring), never the
    protocol guarantees."""

    @abstractmethod
    def get_task(self, task_id: TaskId) -> Optional[Task]:
        """The node as it stands NOW — its latest version. `None` if this id was never assigned."""
        ...

    @abstractmethod
    def save_task(self, task: Task) -> None:
        """Write the node's current version. The LOG is what records the change (`append_audit`); this
        holds only the projection of it, which is why a lost write here is recoverable and a lost
        log entry is not."""
        ...

    #: what makes `update_task`'s read and write one step, in a store with concurrent writers
    _one_write = contextlib.nullcontext()

    @property
    def one_write(self):
        """That step's lock, for a writer that reads a node and writes it whole (the log's pump, `mutations.apply`)."""
        return self._one_write

    def update_task(self, task_id: TaskId, **fields) -> Task:
        """Write these fields of the node as it stands now, nothing else of it: a verb off the log's pump writes its own
        field beside a pump that moves the state."""
        with self._one_write:
            task = self.get_task(task_id)
            for name, value in fields.items():
                setattr(task, name, value)
            self.save_task(task)
        return task

    @abstractmethod
    def get_all_tasks(self) -> list[Task]:
        """Every node of this graph, terminal ones included — the frontier and the metrics both read the
        whole set, and a store that hid settled nodes would make `q_V` measure a different question."""
        ...

    def task_view(self) -> dict:
        """{id: Task} to READ, never to change or hand on: the graph's own walks (a subtree, the live edges) asked
        for a copy of every node at every step — 2,344 whole copies for one question on a 421-node graph, quadratic
        in its size (measured 2026-11-13). A store that keeps its nodes answers with them as they are."""
        return {str(t.id): t for t in self.get_all_tasks()}

    def kept(self, key, read: Callable[[], object]):
        """`read()`'s answer, kept until this store's next write: a reading derived from the whole graph (its live
        edges, a subtree, the waits) asked again at every node a question walks made each answer grow with the
        graph's square (measured 2026-11-18). A store that cannot tell a write reads anew — the answer is the same."""
        return read()

    def one_read(self):
        """One reading of the store: a store that asks whether another writer moved
        the file before each kept answer asks it once here (`SqliteStorage`). A store with no other writer has nothing
        to ask."""
        return contextlib.nullcontext()

    @abstractmethod
    def get_children(self, task_id: TaskId) -> list[Task]:
        """The nodes this one was decomposed into (D), in no guaranteed order. Empty for a leaf."""
        ...

    @abstractmethod
    def get_parent(self, task_id: TaskId) -> Optional[Task]:
        """The node this one covers a criterion of — `None` for a root. Its Del is this node's ISSUER
        (§10.1), which is what makes the parent lookup a protocol question and not a convenience."""
        ...

    @abstractmethod
    def get_active_tasks(self) -> list[Task]:
        """All tasks in non-terminal states."""
        ...

    @abstractmethod
    def get_check_results(self, task_id: TaskId) -> list[CheckResult]:
        """The last CHECK battery run for this node. Empty means NOT RUN, never "clean": a caller that
        reads absence as green turns a missing check into a passing one (§2.3)."""
        ...

    @abstractmethod
    def store_check_results(self, task_id: TaskId, results: list[CheckResult]) -> None:
        """Replace the cached battery for this node. Wholesale, because a partial refresh leaves two
        answers about one graph shape and the older one is indistinguishable from the newer."""
        ...

    @abstractmethod
    def get_recommendation(self, task_id: TaskId) -> Optional[Recommendation]:
        """The last AI-layer recommendation for this node, if one was stored. Advisory: nothing in the
        protocol is gated on it."""
        ...

    @abstractmethod
    def store_recommendation(self, task_id: TaskId, rec: Recommendation) -> None:
        """Keep the latest recommendation for this node, replacing any earlier one."""
        ...

    @abstractmethod
    def add_dep_edge(self, edge: DepEdge) -> None:
        """Record a dependency, declared or discovered — a record of its own (§2.7: Dep is a primitive beside T)."""
        ...

    @abstractmethod
    def remove_dep_edge(self, edge: DepEdge) -> None:
        """Drop one record equal to `edge`: a declared and a discovered record of one pair are two records, and
        rewriting one must not take the other. A no-op when it is not there."""
        ...

    @abstractmethod
    def get_dep_edges(self) -> list[DepEdge]:
        """Every dependency in this graph, declared and discovered alike. `q_Dep` is the ratio between
        the two, so an adapter that returned only the declared ones would report a perfect score."""
        ...

    @abstractmethod
    def append_audit(self, row: dict) -> None:
        """Append ONE signal-log entry (append-only — the Thm 11/Inv-7 carrier; state = fold(log))."""
        ...

    @abstractmethod
    def load_audit(self) -> list[dict]:
        """The full signal log, oldest-first (hydrates the AuditLog on engine construction)."""
        ...

    # --- OPTIONAL EXTENSIONS (feature-level degraded modes, named per method) ---

    def store_critique(self, task_id: TaskId, critique_json: str) -> None:
        """Persist a node's L2 critique (the validation record). Default no-op so
        existing storages stay valid; memory/sqlite override."""
        ...

    def get_critique(self, task_id: TaskId) -> Optional[str]:
        """The stored Level-2 review record (JSON), or `None` if this plan was never reviewed. Absence
        is what the execution gate reads as "not checked" — it is not an empty review."""
        return None

    def critiques_under(self, prefix: str) -> dict:
        """{key: record} of every record stored under a key `prefix` begins (`replaces:` …), in one read; a store with no
        such read asks each node's."""
        return {k: v for t in self.get_all_tasks() if (v := self.get_critique(TaskId(k := f"{prefix}{t.id}")))}

    def store_deliver_result(self, task_id: TaskId, result: str) -> None:
        """Persist the node's LAST DELIVER result (the deliverable pointer — the validator's input;
        must survive a server restart). Default no-op."""
        ...

    def get_deliver_result(self, task_id: TaskId) -> Optional[str]:
        """What the executor handed over in its last DELIVER — the validator's input, kept because it
        must survive a restart between the delivery and the validation."""
        return None

    def store_exec_verdict(self, task_id: TaskId, verdict_json: str) -> None:
        """Persist a node's EXECUTION-validation verdict (the validate_result record; ≠ critique = the
        PLAN's L2). One record per node — the current delivery's verdict. Default no-op."""
        ...

    def get_exec_verdict(self, task_id: TaskId) -> Optional[str]:
        """The stored execution verdict (JSON) for this node, or `None`. Stamped with the generation it
        validated, so a reader can tell a verdict about THIS delivery from one about an earlier one."""
        return None

    def store_setting(self, key: str, value: str) -> None:
        """Persist one project-level setting — today the MODE (who holds which nodes). Default no-op:
        a storage without it runs every project with no mode set, which is the behaviour before modes."""
        ...

    def get_setting(self, key: str) -> Optional[str]:
        """A stored project-level setting, or `None` if it was never set."""
        return None

    def saved_together(self):
        """What is written inside is saved whole, or none of it: a move's state and its row (§12.11). Default: nothing to
        undo, for a medium whose writes cannot fail one by one."""
        return contextlib.nullcontext()

    def once_saved(self, follow) -> None:
        """`follow()` once what was written so far is saved: after `saved_together`'s end, or now where none is open."""
        follow()

    def task_as_written(self, task_id: TaskId) -> Optional[Task]:
        """The node as the medium holds it inside the open write (`saved_together`), no other writer landing between this
        read and its commit — what a move decided on another reading is checked against. Default: `get_task`, for a
        medium only this process writes."""
        return self.get_task(task_id)

    def swap_settings(self, change) -> None:
        """Read and write settings as ONE act no other writer of the store lands inside: `change(get)` reads what it
        needs by `get(key)` and returns the `{key: value}` to store. The clock's beat is decided so (`keep_the_beat`):
        two processes may open one store. Default: one lock of this process — an adapter shared across processes
        overrides it with the store's own."""
        with _ONE_SWAP:
            for k, v in change(self.get_setting).items():
                self.store_setting(k, v)

    def get_reading(self, key: str) -> Optional[str]:
        """What a reading of the project's repositories kept under `key` (`past`), or `None`. Default: among the
        settings — a store with no place of its own for them."""
        return self.get_setting(key)

    def store_reading(self, key: str, value: str) -> None:
        """Keep a reading of the project's repositories (`get_reading`)."""
        self.store_setting(key, value)

    def swap_readings(self, change) -> None:
        """Read and write readings as one act (`swap_settings`)."""
        self.swap_settings(change)

    def log_pipeline(self, ts: str, source: str, message: str) -> None:
        """Persist one pipeline observation line (live token TICKS are excluded by the caller —
        they update in place and are WS-only noise). Default no-op so existing storages stay valid."""
        ...

    def get_pipeline(self, limit: int = PIPELINE_PAGE, about: str = "") -> list[dict]:
        """The most recent pipeline lines beginning with `about`, oldest-first: [{ts, source, message}]."""
        return []

    def log_usage(self, row: dict) -> None:
        """Persist ONE model call's cost and tokens: {ts, stage, model, node_id, input_tokens,
        output_tokens, cache_input_tokens, cost_usd}.

        What a project cost is a question the system could not answer about itself: the numbers
        existed per call, inside whichever verb happened to run, and were printed into a progress
        line as text. Nothing accumulated them, so "what did this graph cost" had no answer, and an
        experiment measuring cost had to reconstruct it from its own side of the wire — which works
        only for the calls that side makes. Default no-op so existing storages stay valid."""
        ...

    def get_usage(self, limit: int = USAGE_PAGE) -> list[dict]:
        """The recorded model calls, oldest-first."""
        return []

    def models_run(self, node_id: str, stage: str, since: str) -> list[str]:
        """The models `stage`'s calls booked to the node since `since` (a row's `ts`) ran on, costliest first — a refusal,
        which spends nothing, names none."""
        cost: dict = {}
        for r in self.get_usage(10 ** 9):
            if r["node_id"] == node_id and r["stage"] == stage and r["ts"] >= since and r["model"] and any(
                    (r.get(k) or 0) > 0 for k in ("cost_usd", "input_tokens", "output_tokens", "cache_input_tokens")):
                cost[r["model"]] = cost.get(r["model"], 0) + (r.get("cost_usd") or 0)
        return sorted(cost, key=lambda m: (-cost[m], m))


#: the place a stop names where this host refused what it was asked to start (`ExecutionPort.agents_refused`)
THIS_HOST = "this host"
#: where a call into a container keeps the image's own PATH while the system's directories come first for the call itself
WORK_PATH = "GFSO_WORK_PATH"
#: the head of a shell's text that runs a build or a check: it finds the programs of the image it was declared to run in,
#: a virtual environment's among them — but those under the home last: the home is the agent's to write, and a pinned
#: check whose later step runs a program by name found what the delivered code of its earlier step laid there (critic)
IN_THE_WORKS_PATH = (f'if [ -n "${WORK_PATH}" ]; then o=$IFS IFS=: w= h=; for p in ${WORK_PATH}; do case $p in "$HOME"|"$HOME"/*) '
                     'h=$h:$p;; *) w=$w:$p;; esac; done; IFS=$o; export PATH="${w#:}$h"; fi; ')


class PlaceUnavailable(OSError):
    """The execution place cannot start anything now (its container daemon does not answer): a state of the
    environment that stops the whole project, or holds the one node that met it (`Engine.place_down`), not a call that was
    cut nor a report that did not parse. An OSError, so a door that already falls back on a place it cannot use does."""

    def __init__(self, place: str, why: str, lifts: str = ""):
        super().__init__(f"the execution place {place} is unavailable: {why}")
        self.place, self.why, self.lifts = place, why, lifts   # …`lifts`: what its writer does meanwhile, where a door says


class RecordUnread(RuntimeError):
    """The record of a session's commands could not be read as it stands (`ExecutionPort.commands_of`): no evidence either
    way, so a fault of the system's — never a refusal of the session's move, nor a stop laid on its stream."""


#: on a door's answer: it refused the act for a cause of the place no wait lifts (`AgentsRefused`, a validation's door
#: refusals, `validate.after_no_verdict`) — no stop of the project, the cause the issuer's to read
STRUCTURAL = "structural"


#: …and on one refused for the execution place down, which a wait lifts: [the place, why]
PLACE_DOWN = "place_down"


class AgentsRefused(PlaceUnavailable):
    """A base no session of its project may run in (`ExecutionPort.agents_refused`): no wait lifts it, so it stops no
    project; the door answers it with its cause (`STRUCTURAL`)."""


class RoleLost(AgentsRefused):
    """A node's performer is no role of its project now: its sessions and a chat's delivery in its place wait for the role,
    or for a re-issue — no input of the node spent, the project's other nodes going on (`executions.refuse_lost`)."""


class HeldForItsIssuer(RoleLost):
    """A role's node consented to on this host before its project had a container: no session starts beside one, so its next
    round waits for its issuer's re-issue (`sessions.unattended_here`)."""


class TurnOver(RoleLost):
    """A turn of the system's whose project got a container while it ran: ended with nothing written, asked again
    (`executions.turn`)."""


class FilesPort(ABC):
    """THE FILES OF A PLACE, read and written where the place is — an execution's (`ExecutionPort.files`): the system
    touches a node's place, a validator's copy, a scratch round, a temp or its own copies through these alone, since a
    place may stand nowhere on this host."""

    @abstractmethod
    def exists(self, path: str) -> bool:
        """Does anything stand at `path` — a link included, even one to nothing?"""
        ...

    @abstractmethod
    def is_dir(self, path: str) -> bool:
        """Is `path` a directory (through a link)?"""
        ...

    @abstractmethod
    def listdir(self, path: str) -> list[str]:
        """The names in the directory `path`; none where it is no directory."""
        ...

    @abstractmethod
    def read_bytes(self, path: str, size: Optional[int] = None) -> Optional[bytes]:
        """The file's bytes — its first `size` where given — or None where no file stands."""
        ...

    @abstractmethod
    def write_bytes(self, path: str, data: bytes) -> None:
        """`data` as the file `path`, its directories made. A failure raises `OSError`."""
        ...

    @abstractmethod
    def mkdir(self, path: str) -> None:
        """The directory `path`, its parents made; there already is fine."""
        ...

    @abstractmethod
    def read_tree(self, path: str) -> Optional[dict]:
        """{path relative to `path`, posix: bytes} of every regular file under the directory `path` — one walk, a link
        not followed — or None where it is no directory."""
        ...

    @abstractmethod
    def subdirs(self, path: str, depth: int) -> list[str]:
        """The directories under `path`, `depth` levels down at most, relative and posix — one walk, a link not
        followed; none where it is no directory."""
        ...

    @abstractmethod
    def remove_matching(self, path: str, patterns: list) -> None:
        """Every entry but a directory under `path` matching one of `patterns` (globs relative to it) removed — a link
        as a link, none followed on the way; none there is fine."""
        ...

    def read_text(self, path: str) -> Optional[str]:
        """The file as UTF-8 text, undecodable bytes replaced, or None where no file stands."""
        return None if (b := self.read_bytes(path)) is None else b.decode("utf-8", errors="replace")

    def write_files(self, base: str, files: dict) -> None:
        """{path relative to `base`: bytes} written under `base` — one operation where a call costs one."""
        for rel, data in files.items():
            self.write_bytes(str(Path(base) / rel), data)

    def seal_files(self, base: str, files: dict) -> None:
        """`files` laid under `base` as the system's: what an agent's code run beside them may add to, never change, move
        or remove — a validator's pinned inputs (`procedure.materialize_inputs`). A host's own files hold no owner apart from
        the agent's, so here it is `write_files`."""
        self.write_files(base, files)

    def mkdtemp(self, prefix: str, dir: str) -> str:
        """A new empty directory of its own under `dir`, named `prefix` and a random tail."""
        self.mkdir(d := os.path.join(dir, f"{prefix}{uuid.uuid4().hex[:8]}"))
        return d

    def mark(self, path: str) -> None:
        """`path`'s lender named beside it, where a later start reclaims what a killed lender left (this host's)."""

    def holds(self, path: str) -> bool:
        """Is `path` in a place held apart from this host (`files_at`)? This host holds none apart."""
        return False

    def old_layout(self) -> tuple:
        """The system directories beside a base this holds, as laid out before each named its project (`unprojected`)
        — none on this host, where they still stand as they were."""
        return ()


class ExecutionPort(ABC):
    """WHERE a session or a command runs — this host, or a place isolated from it — as opposed to WHO answers
    (`LLMProviderPort`) and who pumps the signals (`RunnerPort`). A launch touches the host only through it: the
    program it finds, the process it starts and ends, the scratch place it lends, the directory the agent CLI keeps
    its conversations in. One server can then run every project's work isolated without a second server. A launch
    the place cannot start raises `PlaceUnavailable`."""

    #: its places' files, read and written where they are (`FilesPort`)
    files: "FilesPort"
    #: the Python a system script is run with here
    python = sys.executable
    #: does each session stand in a place of its own (`session`)? There a validator never works in its executor's place —
    #: a delivery it could not copy is not validated (§10.3); this host holds no place apart, and a validator without a copy
    #: works in the place, alone
    apart = False

    def to_inside(self, text: str) -> str:
        """`text` with every path spelled as the host does respelled as this execution sees it."""
        return text

    def to_outside(self, text: str) -> str:
        """`text` with every path spelled as this execution sees it respelled as the host does — a container's mount
        points; on this host, as it is."""
        return text

    def door(self, credential, upstream: str) -> Optional[tuple]:
        """(base URL, key): where a model client started here reaches its provider's `upstream`, through a door that
        holds `credential` itself, and the key the client presents there in its place — so no agent process holds the
        credential; None where the client must hold it (this host)."""
        return None

    #: does a model client started here run its commands apart from itself (`commands_env`)?
    commands_apart = False

    def commands_env(self) -> dict:
        """What a model client started here takes into its environment to run each of its commands apart from itself,
        where none of them reaches the client — that place started; {} where they run beside it (this host)."""
        return {}

    def commands_of(self, proc) -> Optional[list]:
        """The record of the commands the client `proc` ran apart (`commands_env`), each as the system ran it, read as it
        stands now — None where none is kept (this host); `RecordUnread` where it could not be read so."""
        return None

    def command(self, command: str, *, cwd: str, timeout: float, env: Optional[dict] = None):
        """A model's shell command, run for a provider that runs its own tools: as a client's commands run where they
        run apart (`commands_env`), recorded the same way; here, through this place's shell."""
        shell = self.shell()
        return self.run([shell, "-c", command] if shell else ["cmd", "/c", command], cwd=cwd, timeout=timeout, env=env)

    @property
    def tool_files(self):
        """The files a model's file tools reach, where its provider runs them itself."""
        return self.files

    def commands_ended(self) -> None:
        """A run of such commands (`command`) over: what they left running ends with it, where the system can end it."""

    def unavailable(self, storage: bool = False) -> Optional[str]:
        """Why this place cannot start a call now, or None where it can — a cheap health check; with `storage`, its
        storage asked too (a probe that costs a call: while the place stands stopped). This host always can."""
        return None

    def agents_refused(self) -> Optional[str]:
        """Why the work the system dispatches — an executor's session, a model with tools whose commands nobody watches —
        may not run here, or None where it may: a place isolated from the host holds it."""
        return None

    @abstractmethod
    def which(self, program: str) -> Optional[str]:
        """The program as this execution would start it, or None where it has none."""
        ...

    @abstractmethod
    def popen(self, args: list[str], *, env: dict, cwd: str, **pipes):
        """Start `args` in `cwd` with exactly `env`, with no window and in a group of its own; the process answers
        `subprocess.Popen`'s stdin/stdout/poll/wait/kill/pid."""
        ...

    @abstractmethod
    def end(self, proc) -> None:
        """End the process AND what it started, however far it got, and stop holding it. Repeating it is harmless."""
        ...

    @abstractmethod
    def temp_root(self) -> str:
        """The directory a temporary file must stand in to be seen where this execution runs — a packet's inputs or
        lists named to an agent are read there, not here; made and written through `files`."""
        ...

    @contextmanager
    def scratch(self, prefix: str, *, system: bool = False, dir: Optional[str] = None):
        """A context manager lending an empty directory of its own under `dir` — else `temp_root` —, made and removed
        where this execution runs (`FilesPort.mkdtemp`, `remove_tree`; a removal that fails leaves it). `system`: for
        the system's own copies and checks — where an isolated place gives its sessions a temp, one none of them reaches
        but a session handed a directory in it. This host has one temp."""
        d = self.files.mkdtemp(prefix, dir or self._scratch_root(system))
        try:
            yield d
        finally:
            with suppress(OSError):
                self.remove_tree(d)
            with suppress(OSError):
                self.remove_tree(d + LAID)              # …and what the system laid beside it (`laid_beside`)

    def _scratch_root(self, system: bool) -> str:
        """Where `scratch` lends its directories."""
        return self.temp_root()

    def temp_of(self, place: Optional[str]) -> str:
        """The temp a session working in `place` holds — where the system lays what it is to read (its inputs, its
        long lists); an isolated place gives each node one of its own. This host has one temp."""
        return self.temp_root()

    @abstractmethod
    def state_dir(self):
        """Where the agent CLI started here keeps its state — the conversations a session continues live under it —,
        read and written through `files` alone: an isolated place keeps it on no host file system."""
        ...

    def state_seen(self) -> str:
        """`state_dir` as a process started here names it — the CLI reads its hooks' paths there, not the host's."""
        return str(self.state_dir())

    @abstractmethod
    def run(self, args: list[str], *, cwd: str, timeout: float, env: Optional[dict] = None):
        """A command to its end in `cwd`: a `CompletedProcess` with text output; past `timeout` it is ended whole and
        `TimeoutExpired` reaches the caller."""
        ...

    @abstractmethod
    def shell(self) -> Optional[str]:
        """The shell the plan's probes are written for, as this execution starts it, or None where it has none."""
        ...


    @abstractmethod
    def copy_tree(self, src: str, dst: str, leave_out: tuple = (), timeout: float = 1800) -> None:
        """`src` as it stands where this execution runs — every file, symlinks as links, times kept — at `dst`, which
        does not exist yet, but the paths of `leave_out` (relative to `src`, `/`-separated). A failure raises `OSError`;
        a copy still running past `timeout` seconds is ended, `TimeoutExpired`."""
        ...

    @abstractmethod
    def remove_tree(self, path: str) -> None:
        """`path` gone, whatever it holds — a read-only directory a test made in it included. Gone already is fine."""
        ...

    def pipe(self, args: list[str], *, cwd: str, into: "ExecutionPort", into_args: list[str], into_cwd: str,
             timeout: float, env: Optional[dict] = None, into_env: Optional[dict] = None) -> tuple:
        """`args` run here in `cwd`, what it prints fed as it comes to `into_args` run where `into` runs, in `into_cwd`
        — one OS pipe between the two processes (`popen`), never read here: what it carries is bounded by the disk it
        lands on, not by this process's memory. (the first's exit code, its errors, the second's `CompletedProcess`
        with text out); past `timeout` both are ended and `TimeoutExpired` reaches the caller."""
        bytes_out = {"stdout": subprocess.PIPE, "stderr": subprocess.PIPE}
        a = self.popen(args, env=env, cwd=cwd, stdin=subprocess.DEVNULL, **bytes_out)
        try:
            b = into.popen(into_args, env=into_env, cwd=into_cwd, stdin=a.stdout, **bytes_out)
        except BaseException:
            self.end(a)
            raise
        a.stdout.close()                   # …the second holds the pipe alone: the first sees it close when it ends
        got: dict = {}
        readers = [threading.Thread(target=lambda k, f: got.__setitem__(k, f.read()), args=kf, daemon=True)
                   for kf in (("err", a.stderr), ("out", b.stdout), ("berr", b.stderr))]
        for t in readers:
            t.start()
        try:
            b.wait(timeout)
            a.wait(60)
        finally:                           # …ended either way: a call left adopted, or running inside past its time
            self.end(a)
            into.end(b)
        for t in readers:
            t.join(60)
        text = lambda k: into.to_outside((got.get(k) or b"").decode("utf-8", errors="replace"))
        return a.returncode, text("err"), subprocess.CompletedProcess(into_args, b.returncode, text("out"), text("berr"))

    def copy_base(self, base: str, dst: str) -> None:
        """A copy at `dst` of `base`, the tree the work starts from: here one the system imported, held as committed."""
        self.copy_tree(base, dst)

    def keep_build(self, path: str) -> Optional[str]:
        """What the build that has just run in the copy `path` left outside its tree kept for whoever reads that build:
        a session standing in `path` from its next start, and each copy made of it (`copy_built`), until `drop_build`.
        A failure raises `OSError`; why it is not kept is the answer, None where it is. On this host it stands beside the
        copy already."""

    def carries_build(self, path: str) -> bool:
        """Does what a build left outside its tree stand with `path`, the copy it ran in or one made of it?"""
        return True

    def copy_built(self, src: str, dst: str) -> None:
        """A copy at `dst` of `src`, a built delivery (or a directory of it): its tree (`copy_tree`) and what its build left
        outside it, each its own — the one way a run is given a delivery built once. The tree alone is not that delivery:
        a build that installed what the checks import had them all fail on the import."""
        self.copy_tree(src, dst)

    def drop_build(self, path: str) -> None:
        """What `keep_build` kept of the build in `path` gone, every session standing on it ended first. None kept is
        fine."""

    @contextlib.contextmanager
    def system_writes(self, path: str, removing: bool = False):
        """The system itself writing under `path` — a commit, a carry, a join, a copy, `removing` one —: none of it a
        node's growth against its disk bound (`execution.DiskLedger`). This host keeps no bound."""
        yield

    def release(self, path: str) -> None:
        """The session standing in `path` ended, and whatever its processes left running with it — its files stay: a
        validator's round outlives its run as the record of what it ran, and nothing of its run may go on writing there.
        Where it has no session of its own (this host: one place for all), nothing to end."""
        if (s := self.session(path)) is not self:
            s.stop()

    def client(self) -> "ExecutionPort":
        """Where a model client of this session runs, as opposed to what the system runs over its place. This host is
        one place for both."""
        return self

    def session(self, cwd: str, agent: Optional[str] = None) -> "ExecutionPort":
        """Where an agent's session working in `cwd` runs, as opposed to the system's own commands: an isolated place
        may give each session a boundary of its own, shown as `agent`'s. This host is one place for both."""
        return self

    def stop(self) -> None:
        """Release what this execution holds for its project — its goal settled, or the project deleted. The host
        holds nothing."""


#: the suffix of the mark naming a lent directory's lender, beside it (`HostFiles.mkdtemp`) — never inside, where it
#: would be copied with the work
OWNER = ".owner"


class HostFiles(FilesPort):
    """The files of a place that is this host (`LocalExecution`): plain host calls."""

    def exists(self, path: str) -> bool:
        return os.path.lexists(path)

    def is_dir(self, path: str) -> bool:
        return os.path.isdir(path)

    def listdir(self, path: str) -> list[str]:
        return os.listdir(path) if os.path.isdir(path) else []

    def read_bytes(self, path: str, size: Optional[int] = None) -> Optional[bytes]:
        if not os.path.isfile(path):
            return None
        with open(path, "rb") as f:
            return f.read(-1 if size is None else size)

    def write_bytes(self, path: str, data: bytes) -> None:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_bytes(data)

    def mkdir(self, path: str) -> None:
        os.makedirs(path, exist_ok=True)

    def mkdtemp(self, prefix: str, dir: str) -> str:
        """…its lender named beside it (`OWNER`: this process's pid): a lender killed before its removal — a `finally`
        a killed process never runs — leaves it to a later start's reclaim (`adapters.leftovers`), never to the disk
        for good (8.2 GB of one check's copy outlived a server restarted mid-check, 2026-11-27)."""
        d = super().mkdtemp(prefix, dir)
        self.mark(d)
        return d

    def mark(self, path: str) -> None:
        """`path`'s lender named beside it (`OWNER`): this process."""
        try:
            Path(path + OWNER).write_text(str(os.getpid()), encoding="ascii")
        except OSError:
            pass        # …unmarked, it is no reclaim's to decide: the lending itself stands

    def read_tree(self, path: str) -> Optional[dict]:
        if not os.path.isdir(path):
            return None
        return {Path(d, f).relative_to(path).as_posix(): Path(d, f).read_bytes()
                for d, _, fs in os.walk(path) for f in fs if Path(d, f).is_file() and not Path(d, f).is_symlink()}

    def subdirs(self, path: str, depth: int) -> list[str]:
        return [Path(d, x).relative_to(path).as_posix() for d, xs, _ in os.walk(path)
                if len(Path(d).relative_to(path).parts) < depth for x in xs if not os.path.islink(os.path.join(d, x))]

    def remove_matching(self, path: str, patterns: list) -> None:
        for p in [p for g in patterns for p in Path(path).glob(g) if p.is_symlink() or not p.is_dir()]:
            p.unlink(missing_ok=True)


#: a base's project directories stand beside it, under this prefix and the base's name, each holding its project's
#: places and every system directory of the project (`ContainerExecution`)
NODES = ".gfso-nodes-"
#: what a shell and Docker's `--mount` do not read as a name's own: all but a word's characters and `.+@=-`
_UNSAFE = re.compile(r"[^\w.+@=-]+")


def place_name(base: str) -> str:
    """A base's name as the system's directories beside it carry it. Those names are the system's, and a shell reads
    them: a pinned check's `{inputs}` lies under them and is replaced unquoted into its command, so a base `word top`
    split every such check's argv, and a comma ended a `--mount`'s field. Each unsafe byte as `~xx`: still readable, read
    back by `base_named` (a node's packet names its base from its place, so a hash would lose it), and so two bases
    never share one; a name with nothing unsafe stands as it is, so no place of one moves."""
    return _UNSAFE.sub(lambda m: "".join(f"~{b:02x}" for b in os.fsencode(m[0])), base)


def nodes_dir(base: str) -> str:
    """The name of the directory (`nodes_root`) that holds the projects' places of a base named `base`."""
    return NODES + place_name(base)


def _unescaped(name: str) -> str:
    return os.fsdecode(re.sub(rb"~([0-9a-f]{2})", lambda m: bytes.fromhex(m[1].decode()), os.fsencode(name)))


def base_named(nodes: str) -> str:
    """The base's name a `nodes_dir` was made from; one recorded before `place_name` holds no escape and reads as it is."""
    return _unescaped(nodes.removeprefix(NODES))


#: where the installation keeps the places of every base it works on: its own state, never the user's file system around
#: the repository — places beside it grew `.gfso-nodes-<repo>` next to the user's work (6.5 GB once, 2026-11-14), and a
#: tester found them there. One directory per base's parent, named by a short hash of it (the parent's path spelled whole
#: made the deepest places too long for Windows, measured), the parent's path in a file beside (`PARENT`): a place is read
#: back to its base by one local read, no subprocess — the transition bus asks it.
PLACES = "places"
PARENT = "parent"
#: where, on this host, the installation keeps the validators' rounds (`execution.scratch_of`): beside the places, never
#: under a project's directory, whose path grows with the base's, the project's and the node's names — a validator's copy of
#: a delivery stood 108 characters past the data directory and more, and the delivered repository's own tests, nesting
#: ~110 of theirs below it, met Windows' 260 for a working directory and a file: 187 failed where 5042 passed (2026-11-25)
ROUNDS = "rounds"


def nodes_root(base) -> Path:
    """The directory that holds the projects' places of the git base `base`: `<data>/places/<hash of its parent>/<nodes_dir>`,
    the parent written beside on its first naming."""
    # …by the parent as resolved (a link, a junction): one spelling of it is one directory, and the places stand where
    # the system reads them back resolved (`_real`) — an unresolved home behind a link refused every call (critic)
    b = Path(os.path.abspath(base))
    root = Path(os.path.realpath(_config.data_dir())) / PLACES / hashlib.sha1(
        os.path.normcase(os.path.realpath(b.parent)).encode()).hexdigest()[:10]
    if not (root / PARENT).is_file():
        root.mkdir(parents=True, exist_ok=True)
        (root / PARENT).write_text(str(b.parent), encoding="utf-8")
    return root / nodes_dir(b.name)


def base_of_nodes(nodes) -> Path:
    """The base whose `nodes_root` is `nodes`; a directory made beside its base before 2026-11-15 reads as it was laid
    out then."""
    n = Path(nodes)
    if n.parent.parent.name == PLACES and (n.parent / PARENT).is_file():
        return Path((n.parent / PARENT).read_text(encoding="utf-8")) / base_named(n.name)
    return n.parent / base_named(n.name)


#: what names a validation's scratch beside the place it validates (`scratch_of`)
SCRATCH = ".gfso-scratch-"
#: what names an issuer's contact among a node's validation rounds — the rounds' rotation leaves it alone, the reclaim
#: of what a killed lender left takes it (`adapters.leftovers`)
CONTACT_ROUND = "issuer_"
#: what names one batch's directory in its validation's round (`<round>/batch<N>`): a session's writable root of its
#: own, so a process one batch's validator left behind reaches no other batch's copy of the delivery
BATCH = "batch"
#: what names, beside a validator's round or batch (`<root>.laid`), the directory the system lays what that validator reads from
#: the system's record — a pinned probe's inputs: written by
#: the system alone, mounted read-only to the validator, so nothing the delivered code it runs does rewrites them
LAID = ".laid"


def laid_beside(at) -> Path:
    """Where the system lays what a validator working at `at` reads from its record: beside the writable root `at` lies in —
    one entry of a project's system directory (a validation's or a contact's round, the system's own checks' directory),
    or a round's batch (`<scratch>/<round>/batch<N>`); off a project's directories, `at` itself — as `<root>.laid`, at
    `at`'s path under it. Never under the root: a delivered program run there renames a read-only directory away as
    easily as it writes a file (a scope's nodes stand under their batch, the system's copy under its directory). A
    round of this host's (`ROUNDS/<project>/<scratch>/<round>`) is a round as one among a project's places is."""
    at = Path(at)
    root = next((a for a in (at, *at.parents) if a.name.startswith(BATCH) and a.parent.parent.name.startswith(SCRATCH)
                 or a.parent.name.startswith(".") and a.parent.parent.parent.name.startswith(NODES)
                 or a.parent.name.startswith(SCRATCH) and a.parent.parent.parent.name == ROUNDS), at)
    return Path(str(root) + LAID) / at.relative_to(root)
#: what keys, in a project's settings, the name of each of its volumes by its role (`places`, `state`): the system's
#: record that its places moved into them — from there on no place nor round is looked for on this host
#: …and beside them the base and the image they were made over (`base`, `image`): what an export reads them by
VOLUME = "volume:"
#: what keys, in a project's settings, its id — random, made once at the record's first opening (`runtime`) and set on
#: every volume made for it (`execution.ID`): what no other project carries under any spelling of its name
PROJECT_ID = "project_id"
#: what keys a place in the record of the places made, by its path (`made.made`)
MADE = "place-made:"
#: a system directory as it stood directly beside a base before each named its project


def unprojected(path) -> bool:
    """Is `path` under a system directory laid out before every one named its project — a scratch, a temp, system
    copies directly beside a base an execution holds (`FilesPort.old_layout`), not among a project's places? No
    container mounts one any more: nothing there stands for a check to run. By the holders' bases, never by a name:
    a directory an agent named `.gfso-tmp-x` in its place was read so, its findings no longer demanded (critic)."""
    p = os.path.normcase(os.path.abspath(path))
    return any(p.startswith(os.path.normcase(str(d)) + os.sep) for f in _HOLDERS for d in f.old_layout())


#: the files of the places held apart from this host, latest first — the system's own table of where each place is
_HOLDERS: list = []


def hold_places(files: FilesPort, held: bool = True) -> None:
    """`files` hold their places (`files_at`) from now on — or, `held` False, no longer: their project is gone."""
    with suppress(ValueError):
        _HOLDERS.remove(files)
    if held:
        _HOLDERS.insert(0, files)


def files_at(path) -> FilesPort:
    """The files that reach `path`: those holding the place it lies in (`FilesPort.holds`), else this host's. For a
    reader handed a path the system named — a finding's command over a validation round — and no execution in hand: the
    place is found by the system's table, never by what stands at the path: every system directory names its project,
    so of two projects on one base only the path's own holds it."""
    # …save the base itself, which each project on it holds and either reads alike while it is a host directory: the
    # move into volumes makes it a per-project record
    return next((f for f in _HOLDERS if f.holds(str(path))), HOST)


HOST = HostFiles()


class LLMProviderPort(ABC):
    #: may independent calls run at once (`stats.readings`)? A provider says so only where each call stands alone.
    parallel_safe: bool = False
    #: can it run an AGENT — tools, a place, a conversation (`run_agent`)? A provider of one-shots says no;
    #: `validate_result` reads it to refuse before a paid call, every other agent door raises at `run_agent`.
    runs_agents: bool = False
    #: the work tools the LAST agent run reached for, by name — what a verdict's record and the invariants read of a run;
    #: a provider that runs agents keeps its own, set per run (this empty default is never written)
    last_tool_calls: dict = {}
    #: WHERE its processes and commands run (`ExecutionPort`), or None for a provider that runs none here
    execution: Optional["ExecutionPort"] = None

    def run_agent(self, system: str, user: str, allowed_tools: tuple[str, ...], cwd: Optional[str] = None,
                  timeout: Optional[int] = None, max_turns: Optional[int] = None,
                  session: Optional[str] = None) -> str:
        """One agent run with work tools in `cwd`, continuing `session` where named; its final report."""
        raise NotImplementedError(f"{type(self).__name__} runs no agents (`runs_agents` is False)")

    def forget(self, session: str) -> None:
        """Drop a conversation: the work it served is settled. A provider keeping none has nothing to drop."""

    @abstractmethod
    def complete(self, prompt: str, context: str = "") -> str:
        """One zero-tool completion. The whole of this port: an adapter that cannot run tools is still a
        valid provider for the checker, and the verbs that need `run_agent` say so rather than
        failing halfway through a paid call."""
        ...

    def complete_structured(self, system: str, user: str, schema: dict) -> dict:
        """Native structured output: model fills `schema` (fields defined upfront).
        Default = degraded empty (no client); real provider overrides. Returns {} on failure."""
        return {}


class AgentPort(ABC):
    @abstractmethod
    def dispatch(self, agent_id: AgentId, payload: DispatchPayload) -> Optional[SignalData]:
        """Hand a packet to a participant and return their answering signal, or `None` when there is
        nobody to call — a person is an id the engine knows and cannot dispatch to, and the graph
        waits for their own signal rather than inventing one."""
        ...


class VerifierPort(ABC):
    """Runs deterministic verification of a deliverable against a Spec's criteria.

    Implementations are domain-specific (subprocess+stdin, pytest, schema-check, etc).
    Returns one CheckResult per criterion in spec.criteria, in the same order.
    """

    @abstractmethod
    def verify(self, task_id: TaskId, deliverable: str, spec: Spec) -> list[CheckResult]:
        """Check a delivery against the node's criteria deterministically — the issuer's oracle. Returns
        one result per criterion it could decide; what it could not decide it must SKIP, because a
        verifier that passes what it did not run is the false green this system exists to refuse."""
        ...


class ClockPort(ABC):
    """The runtime's time source — Inv-5 (finiteness) enforcement reads THIS, never the wall clock
    directly, so a host can substitute virtual time (tests) or an anchored/tamper-resistant source
    (a real deployment; the clock-anchoring question is a DECLARED open end for implementors —
    the port is the seam, not the answer)."""

    @abstractmethod
    def now(self) -> float:
        """Seconds on this clock — monotonic, and never the wall clock: a fake-clock host drives Inv-5
        timeouts in milliseconds, and a test that slept for real would be measuring the runner."""
        """Current time as epoch seconds (comparable with datetime.timestamp())."""
        ...

    @abstractmethod
    def wait(self, seconds: float) -> None:
        """Block for that long on THIS clock. A host with a virtual clock advances it instead."""
        """Park the calling monitor for `seconds` (virtual time may return immediately)."""
        ...


class SystemClock(ClockPort):
    """The stdlib default. Trivial zero-dependency defaults live WITH their port (the engine may
    import core only — the layer gate); heavier substrates are adapters."""

    def now(self) -> float:
        return time.time()

    def wait(self, seconds: float) -> None:
        time.sleep(seconds)


class RunnerPort(ABC):
    """The execution substrate: WHO pumps the signal queue and ticks the timeout monitor. The
    protocol step itself (validate → transition → effects → audit → events) is a pure function
    of one signal (`engine.loop.process_signal`) — this port only decides how it is driven, so
    an asyncio/distributed host swaps the substrate without touching the core."""

    @abstractmethod
    def new_queue(self):
        """A queue with `put`/`get`/`task_done` — the signal channel the protocol step reads from."""
        """A queue with put/get/task_done/join semantics for SignalData items."""
        ...

    @abstractmethod
    def spawn(self, target, name: str) -> None:
        """Run `target` concurrently. Whether that is a thread, a task or a process is the host's
        business; the protocol only needs it to run and to not block the caller."""
        """Run `target()` on the substrate (daemon semantics: dies with the host)."""
        ...


class ThreadRunner(RunnerPort):
    """The stdlib default: one daemon thread per loop, a thread-safe queue."""

    def new_queue(self):
        return queue.Queue()

    def spawn(self, target, name: str) -> None:
        threading.Thread(target=target, name=name, daemon=True).start()
