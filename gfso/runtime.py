"""Shared CORE construction — the ONE Engine that every interface mirror (HTTP API · MCP · CLI) derives from.

The Engine is the single surface; HTTP API, MCP and CLI are three equivalent wrappers over it (and the UI is a
browser client of the HTTP mirror). Keeping the factory here means the mirrors don't each re-invent it.
"""
from __future__ import annotations

import logging
import os
import re
import sys
import threading
import time
import uuid
from datetime import datetime

from gfso.engine import Engine
from gfso.engine.validation import HELD_AT_START, told
from gfso.core.graph.model import CLOCK, CLOCK_TICKER_KEY, NO_TICK_S, root_of, tickers, time_holds
from gfso.adapters.records import hold_the_clock, home_served, let_the_clock_go
from gfso.adapters.agents.human import HumanAgent
from gfso.adapters.llm.stub import StubLLM
from gfso.adapters.storage.memory import MemoryStorage
from gfso.adapters.storage.sqlite import SqliteStorage, live_nodes, peek_project, settings_of
from gfso.core.types import PROJECT_ID, State
from gfso.demo import seed_demo
from gfso import config as _config
from gfso.config import (data_dir as _config_data_dir, active_project,
                         remember_active_project, DEFAULT_PROJECT)
from gfso.llm import llm_factory
from gfso.roster import AgentRegistry, default_agents, publish_the_workforce
from gfso.delegate import _DISPATCHERS, acts_handed, ensure_dispatcher, probes_handed
from gfso.decompose import kept as _kept_plans
from gfso.signin import THIS_PROCESS, alive
from gfso.tools import is_refusal
from gfso.executions import drop_execution
from gfso.workspaces import drop_host_files, drop_node_branches

Engine.process = THIS_PROCESS     # …every run this process starts ticks under its name (`Engine.process`)

log = logging.getLogger(__name__)


def data_dir():
    """THE state directory: `GFSO_DATA_DIR` if set, else `data/` under the installation's home.

    Anchored on `serverctl.home()` rather than on the current directory, because every default path
    in this package used to resolve against wherever the caller happened to stand — so `gfso run`
    from one directory and the server started from another read different databases, silently, and
    the user's graphs went missing rather than erroring.
    """
    return _config_data_dir()


def build_engine_from_env(*, validate_signals: bool = True, default_storage: str = "sqlite",
                          default_llm: str = "none", seed: bool = False,
                          project: str = DEFAULT_PROJECT, start: bool = True) -> Engine:
    """The ONE Engine factory for every entry point. Reads the environment:
    `GFSO_STORAGE` (sqlite|memory, default `default_storage`) · `GFSO_DB_PATH` (the default project's sqlite path) ·
    `GFSO_LLM` (llm|stub|none, default `default_llm`; `llm` = the real provider via `llm_factory`,
    `GFSO_MODEL` selects its model). Headless entry points (MCP, CLI) take the defaults (sqlite,
    no llm, no seed); `gfso serve` passes default_storage='memory', default_llm='stub'; seeding is opt-in (`--seed`),
    the default project's alone. `project` names its own file (`config.db_path`: one file per project — the
    ProjectRegistry's isolation, and the CLI's with no server up).
    Returns a STARTED engine of `project`, who works there published before its start: the start decides the gap
    since the project's last beat, which reads who carries the work (`time_holds`) — on every path, whoever opens it.
    `start=False`: the record opened to be read, nothing of its run started (`ProjectRegistry.engine(wake=False)`)."""
    named = project != DEFAULT_PROJECT
    seed = seed and not named
    if _config.storage_kind(default_storage) == "sqlite":
        storage = SqliteStorage(str(_config.db_path(project if named else None)))
    else:
        storage = MemoryStorage()

    llm_kind = _config.llm_kind(default_llm)
    if llm_kind in ("llm", "claude"):   # "claude" = the legacy alias for the real-provider path
        llm = llm_factory(model=_config.engine_model())
    elif llm_kind == "stub":
        llm = StubLLM()
    else:
        llm = None

    engine = Engine(storage, HumanAgent(), llm=llm, validate_signals=validate_signals)
    engine.project_name = project    # per-project instruments key off it
    try:  # …who is a machine, read before the start and the stop's question: unpublished, a node a registered executor
        # held read as a person's — its paid session started unattended (critic over 880df12), its server-down gap lost
        publish_the_workforce(engine, default_agents().list())
    except Exception as ex:
        print(f"gfso: the roster could not be read for project {project!r} ({ex})", file=sys.stderr, flush=True)
    acts_handed(engine, default_agents())
    engine.start() if start else engine.read_by_this_build()
    if not engine.graph.setting(PROJECT_ID):         # …once, at the record's first opening since ids exist
        engine.graph.store_setting(PROJECT_ID, uuid.uuid4().hex)
    if start and seed:
        _seeded(engine)
    return engine


def _seeded(engine: Engine) -> None:
    """The demo planted in `engine`'s project where it holds nothing — an act, so on a started engine alone."""
    if not engine.all_tasks():
        seed_demo(engine)


def _runs_by_itself(eng: Engine) -> bool:
    """Must `eng`'s clock run with no one running its work? Where an ASSIGN a crash interrupted waits to be finished
    (`Engine.crash_orphans`), or a live wait is bounded on the wall's clock — a person shares it (`time_holds`): there
    the deadline is never suspended (§12.2, Inv-5), whoever runs the work or none, a person's stop included, and a stop
    the system lifts by itself is lifted by that clock, its probes handed (`probes_handed`). Machine time is the wall
    less every second nobody ran the project: a clock with no run would spend it, so it starts with the run, an act."""
    return bool(eng.crash_orphans()) or (any(t.state != State.IDLE for t in eng.graph.active_tasks())
                                         and not time_holds(eng.graph))


def _tickers(path: str) -> list:
    """[(who, when it last ticked)] of `path`'s project off its record (`model.tickers`): each process whose run ticks it,
    the home's clock (`CLOCK`). A beat nobody is named on is no run: this server's own opening writes one."""
    return [(t["by"], float(t["at"])) for t in tickers((settings_of(path) or {}).get(CLOCK_TICKER_KEY)).values()]


def _run_started(eng: Engine, seed: bool) -> None:
    """`eng`'s run started: its event loop and clock, the demo where `seed`, and its dispatcher (delegation autostart
    rides with the engine, under every entry point)."""
    eng.start()
    if seed:
        _seeded(eng)
    try:
        ensure_dispatcher(eng)
    except Exception as ex:
        # Swallowed, this left a project that never auto-executes and never auto-validates
        # anything for the life of the process — indistinguishable, from outside, from an
        # executor that is merely slow.
        # stderr: stdout is `gfso mcp`'s JSON-RPC channel
        print(f"gfso: delegation dispatcher failed to start for project {eng.project_name!r} ({ex}) — "
              f"nothing will be dispatched or auto-validated there",
              file=sys.stderr, flush=True)


def _closed(eng: Engine) -> None:
    """`eng` stopped and its store closed, where it is a file."""
    eng.stop()
    if close := getattr(eng.graph._storage, "close", None):
        close()


class ProjectRegistry:
    """Multi-project CORE: {project name → Engine}, one SQLite FILE per project (physical isolation IS
    the guarantee — a Dep edge across projects is not even representable; project boundary =
    Dep-closure boundary). A project = one GRAPH (a forest, many roots OK — Dep⊂T×T is
    canon-unrestricted, cross-root Dep is real). The DEFAULT project is the env-configured engine
    (GFSO_DB_PATH / gfso.db) — every existing call keeps working unchanged; named projects live at
    `GFSO_DATA_DIR/<name>.db`. One server process owns the registry (engine-per-process, unchanged)."""
    _NAME_RE = None  # compiled lazily

    def __init__(self, **engine_kwargs):
        self._kw = engine_kwargs
        self._dir = str(data_dir())
        self._engines: dict[str, Engine] = {}
        self._woken: set[str] = set()           # the projects whose run this process started (`engine(wake=True)`)
        self._peeks: dict[str, tuple] = {}     # name → (the file's stamps, its peek)
        # ONE ENGINE PER PROJECT: a page opening a project fires its first reads at once, and each built its own
        # engine — its own dispatcher — and ran the store's migrations over the same file; all but one answered
        # 500 "duplicate column name" and the page drew no graph until reloaded (2026-10-25)
        self._creating = threading.RLock()
        self._active = active_project()
        self.held = Held({n[:-3] for n in (os.listdir(self._dir) if os.path.isdir(self._dir) else ()) if n.endswith(".db")}
                         | ({DEFAULT_PROJECT} if os.path.exists(str(_config.db_path())) else set()),
                         lambda name: self.clocks.beside_now(name))
        ProjectRegistry._NAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
        self.clocks = Clocks(self)      # …kept once its process keeps it (`Clocks.keeping`): its home's server, or one beside

    @property
    def active(self) -> str:
        """The project this process is pointed at right now."""
        return self._active

    def _spelled(self, name: str) -> str:
        """A project's name as it was made: a file system deaf to case found `caps.db` for `Caps`, and a second engine and dispatcher stood
        over one project, its containers read as this host's work (critic, ran)."""
        if name in self._engines:
            return name
        low = name.casefold()
        if low == "gfso":                   # …the default project's own file: a second engine over it, on no list (critic, ran)
            return "default"
        made = [*self._engines, *(f[:-3] for f in os.listdir(self._dir) if f.endswith(".db"))] if os.path.isdir(self._dir) else [*self._engines]
        return next((m for m in made if m == name), next((m for m in made if m.casefold() == low), name))

    def engine(self, project: str | None = None, create: bool = True, wake: bool = True) -> Engine:
        """The project's engine, created lazily; None/'' → the ACTIVE project.

        `create=False` REFUSES an unknown name instead of making one. A read used to create the
        project it was reading: `get_task root project=beta` on a name that did not exist answered
        "unknown task" and left a `beta.db` behind, so every typo became a permanent project — this
        installation had accumulated 315 of them (measured 2026-08-21). Only the verbs that AUTHOR
        create.

        `wake=False` opens the record to be READ and starts nothing of its run — no event loop, no clock, no dispatcher:
        a read is no signal and no act (§11.1), and its reader is no party whose wait the clock bounds (§12.2). A page
        view started a stopped project's engine (the author's ask, ledger #46). The clock of a wait that can fire runs
        on the server's own, on no reader (`Clocks`); the first call that may act starts the rest, once."""
        name = project or self._active
        if not self._NAME_RE.match(name):
            raise ValueError(f"bad project name {name!r} (allowed: [A-Za-z0-9_-], ≤64)")
        name = self._spelled(name)
        if not create and not self.exists(name):
            raise KeyError(name)
        # …open already, and woken where asked: no wait behind another's opening
        if (eng := self._engines.get(name)) is None or wake and name not in self._woken:
            with self._creating:
                eng = self._engines[name] = self._engines.get(name) or self._opened(name)
                if wake and name not in self._woken:
                    # …before anything of it starts: a hold unwritten refuses the act; one a run beside leaves undecided
                    # starts nothing of the system's (`Stops.undecided`), and the next act asks again
                    if self.held.decided(name, eng):
                        self._woken.add(name)
                    _run_started(eng, bool(self._kw.get("seed")) and name == DEFAULT_PROJECT)
        return eng

    def _opened(self, name: str) -> Engine:
        """`name`'s record opened, nothing of its run started. A hold owed and not written yet, it reads held
        (`Stops.unwritten`)."""
        eng = build_engine_from_env(**self._kw, project=name, start=False)
        eng.stops.unwritten, eng.stops.undecided = lambda: self.held.owed(name), lambda: self.held.stands(name)
        eng.stops.started = lambda: self.held.settled(name)
        self._told(name)
        return eng

    def hold_what_stood(self) -> None:
        """The hold of every project that stood on its file — before the server answers (`api.server._lifespan`), so no
        process that opens one beside a server that is up finds none. One that cannot be written stays owed, the clock's."""
        for name in self.names() & set(self.held.names):
            try:
                self.held_where_it_stands(name)
            except Exception as ex:          # one record unwritable leaves the others held
                print(f"gfso: {name!r}'s hold waits for the clock's first pass ({ex})", file=sys.stderr, flush=True)

    def held_where_it_stands(self, name: str) -> None:
        """`name`'s hold written where it stands, its record opened for that alone and closed where nobody has it open — and
        not opened where its file already carries the hold an earlier start wrote: that opening is most of a start's
        wait, a file ~30 ms, and writes nothing new (a stop's time is held by whoever reads it next)."""
        with self._creating:
            if name not in self._engines and ((self._peek(name)[1] or {}).get("stopped") or {}).get("hold"):
                return self.held.settled(name)
            eng = (here := self._engines.get(name)) or build_engine_from_env(**self._kw, project=name, start=False)
            try:
                self.held.decided(name, eng)
            finally:
                if here is None:
                    _closed(eng)

    def run_beside(self, name: str, ended: bool) -> None:
        """A run of `name` in a process beside this one seen, or `ended`: it stands (`Held.beside`) unless this process runs
        it too, decided or started — asked under the lock an act wakes it under, so neither crosses the other."""
        with self._creating:
            if self.held.stands(name) or not (name in self._engines and self._engines[name].running):
                self.held.beside(name, ended)

    def _told(self, name: str) -> None:
        """The registry-list listeners (the UI's project list) told `name` appeared or went."""
        if cb := getattr(self, "_on_create", None):
            try:
                cb(name)
            except Exception:   # a refresh is presentation: a UI missing one must not break the door that made it
                pass

    def exists(self, project: str | None = None) -> bool:
        """Whether the project is made — open here, or its file on disk; `default` always is."""
        name = self._spelled(project or self._active)
        return (name in self._engines or name == DEFAULT_PROJECT
                or os.path.exists(os.path.join(self._dir, f"{name}.db")))

    def use(self, name: str) -> Engine:
        """Switch the ACTIVE project (creates it on first use). Every interface consulting the registry
        (MCP verbs' default, UI) follows — one shared registry per server process, and the choice is
        REMEMBERED: a restart used to put every session that had not re-chosen back into `default`
        without saying so (MCP door, wave 26, 2026-09-06)."""
        eng = self.engine(name)   # validates + creates
        self._active = name = eng.project_name
        remember_active_project(name)
        return eng

    def delete(self, name: str) -> dict:
        """Delete a NAMED project irreversibly: stop its engine (+its dispatcher), close the SQLite
        connection (Windows holds the file lock until then — observed live), remove `<name>.db`
        (+wal/shm). Refused: `default` (the env-configured engine owns no per-project file) and the
        ACTIVE project (switch away first — deleting the ground you stand on is the misclick this
        refusal exists for), and a project with work issued and not ended (`live_nodes`). A registry operation, not a
        graph signal: a project whose work has ended takes its log with it."""
        if not self._NAME_RE.match(name):
            raise ValueError(f"bad project name {name!r} (allowed: [A-Za-z0-9_-], ≤64)")
        name = self._spelled(name)
        if name == "default":
            raise ValueError("the default project cannot be deleted")
        if name == self._active:
            raise ValueError(f"{name!r} is the ACTIVE project — switch away first (use_project)")
        # …nor while its work stands: work ends by CANCEL → CONFIRM_CANCEL (§12.6), and a stop ends none of it
        if live := self.live_nodes(name):
            raise ValueError(f"{name!r} has work issued and not ended ({', '.join(live[:5])}"
                             f"{', …' if len(live) > 5 else ''}) — "
                               "CANCEL its root and let the cancel settle (a stopped project is started for it), "
                               "then delete it")
        self.unmake(name)
        drop_execution(name)       # …its engine loaded or not: a new project of the name inherits no volume
        bases = [c.get("workdir") for c in AgentRegistry().list().values() if c.get("project") == name]
        AgentRegistry().forget_project(name)    # …nor roles
        _kept_plans.forget_project(name)        # …nor a plan it waited on
        # …and its files in the installation's state, LAST and never raising: a file a process still holds (a lock on
        # Windows) left a deletion half-done — the database gone, its roles inherited by a project made again (critic)
        if gone := drop_node_branches(name, bases):
            log.info(f"{name!r} is deleted with its node branches: {gone}")
        if left := drop_host_files(name):
            log.warning(f"{name!r} is deleted; these of its files stay, a process holding them: {left}")
        return self.list()

    def unmake(self, name: str) -> None:
        """Remove a project's engine and file — and nothing else of its name: a refused call that made the project
        leaves none (`kept_if_done`), its roles registered for the name standing."""
        with self._creating:                   # not while that same project is being opened
            eng = self._engines.pop(name, None)
            self._woken.discard(name)
            self.held.names.pop(name, None)    # …a project made again under the name never stood
        if eng is not None:
            try:
                d = _DISPATCHERS.pop(id(eng), None)
                if d:
                    d.stop()
            # A stop that raises must not leave the project HALF-deleted — the files go next.
            # …BUT IT IS NOT NOTHING: the dispatcher is out of the registry and may still be running,
            # polling a database that is deleted three lines below. Nothing owns it any more, so this
            # is the last place that can say so — and a poll against a removed file is what a reader
            # of the log will otherwise be trying to explain (found while naming the swallowed
            # failures, 2026-09-02).
            except Exception as _ex:
                log.warning(f"the dispatcher of {name!r} did not stop ({_ex}); it is unregistered and "
                            f"may still be polling a database this call is about to delete")
            _closed(eng)
        base =os.path.join(self._dir, f"{name}.db")
        for suffix in ("", "-wal", "-shm"):
            try:
                os.remove(base + suffix)
            # -wal/-shm exist only if SQLite made them; their absence is the normal case, not a
            # failure
            except FileNotFoundError:
                pass
        self._told(name)

    def kept_if_done(self, made: bool, eng: Engine, call, **kw):
        """`call(**kw)`'s answer — and a project `made` for it (`exists` false before) unmade if the call refused or raised:
        a refused `set_mode` on a new name made one, on every door (an empty graph listed among the person's, one per
        name tried). One answered `{writing}` stays: its writing may still fill it, and its failure names how it is
        removed where it holds nothing."""
        out = None
        try:
            out = call(**kw)
            return out
        finally:
            if made and (out is None or is_refusal(out)):
                self.unmake(eng.project_name)

    def projects(self) -> list:
        """Every project held: its engine where this process has it open, else its record's path — read, never opened
        as a store (`about` says why)."""
        return [self._engines.get(n) or self._file(n) for n in sorted(self.names())]

    def names(self) -> set:
        """Every project held: every .db in GFSO_DATA_DIR + the loaded ones (default always present) — no file peeked."""
        names = {"default", *self._engines.keys()}
        try:
            names |= {f[:-3] for f in os.listdir(self._dir)
                      if f.endswith(".db") and self._NAME_RE.match(f[:-3])}
        # a data dir that cannot be listed holds no stored projects, and the loaded names above
        # already say so
        except OSError:
            pass
        names.discard("gfso")  # the default project's own file — not a separate project
        return names

    def ids(self) -> list:
        """[(name, its id (`PROJECT_ID`) or None)] of every project held — every record in the data dir, whatever its
        name, the default's and the loaded ones' (a memory store has no file) — read without opening any engine.
        OSError, its cause said, where the dir cannot be listed or a record standing in it cannot be read: unlike
        `names`, nothing is left out — nor merged by name: an id unread is a project whose volumes look nobody's."""
        files = {os.path.join(self._dir, f): f[:-3] for f in os.listdir(self._dir) if f.endswith(".db")}
        files[str(_config.db_path())] = DEFAULT_PROJECT
        out = []
        for path, name in files.items():
            if (got := settings_of(path)) is None and os.path.exists(path):
                raise OSError(f"the record {path} does not read")
            out.append((name, (got or {}).get(PROJECT_ID)))
        return out + [(name, eng.graph.setting(PROJECT_ID)) for name, eng in list(self._engines.items())]

    def list(self) -> dict:
        """{active, projects}: every project held (`names`), the last worked in first."""
        names = self.names()
        # …ordered by when each was last WORKED IN, newest first: the last act of a party or a model call
        # in its log. Alphabetical order made the picker useless the moment the installation had a
        # history (measured: 271 entries, the live one 69th). Nothing has to be deleted to make the list
        # readable (those files are the provenance of past measurements).
        touched = {n: self._touched(n) for n in names}   # once: a peek may change a stamp it reads
        by_recency = sorted(names, key=lambda n: (-touched[n], n))
        return {"active": self._active, "projects": by_recency,
                # The raw stamps too, so a client can group or age them without a second call.
                "last_active": {n: round(touched[n], 0) for n in by_recency}}

    def live_nodes(self, name: str, idle: bool = False) -> list[str]:
        """`name`'s nodes issued and not ended, as its file records them (`live_nodes`)."""
        return live_nodes(self._file(name), idle)

    def tickers(self, name: str) -> list:
        """[(who ticks `name`, when it last did)], as its file records it (`_tickers`)."""
        return _tickers(self._file(name))

    def _file(self, name: str) -> str:
        return str(_config.db_path()) if name == DEFAULT_PROJECT else os.path.join(self._dir, f"{name}.db")

    def stamp(self, name: str) -> float:
        """The file's own write stamp — or its WAL's, where a WAL-mode database's writes land until a
        checkpoint: the file alone kept the stamp of its last checkpoint, so `ui-link-probe`, written
        at 16:43, was listed as 09-07 beneath a hundred finished probes (2026-09-24). An EMPTY WAL is
        not a write — a read-only open creates one — so it does not count."""
        base = self._file(name)
        try:
            stamp = os.path.getmtime(base)
        except OSError:
            return 0.0
        try:
            if os.path.getsize(base + "-wal"):
                stamp = max(stamp, os.path.getmtime(base + "-wal"))
        except OSError:      # no WAL: everything is in the file, and its stamp is the answer
            pass
        return stamp

    def _peek(self, name: str) -> tuple:
        """(the file's stamp, what it holds) — the file read once per write of it: a list of 138
        projects re-read whole on every look would be 138 opens for nothing new."""
        key = self.stamp(name)
        hit = self._peeks.get(name)
        if hit is None or hit[0] != key:
            self._peeks[name] = hit = (key, peek_project(self._file(name)))
        return hit

    def _touched(self, name: str) -> float:
        """When the project was last WORKED IN: its log's last act. The file's stamp moves on a mere
        look too — loading an engine rewrites it, its clock lapses what its deadlines owe — so by it the
        projects read today rose above the runs actually run (2026-10-24). An issuer that a look woke and
        that then acted did work, and that shows. The stamp stands in only for a file with no act yet,
        as taken BEFORE the peek (SQLite drops an invalid WAL when the peek closes)."""
        stamp, p = self._peek(name)
        return (p and p["last"]) or stamp

    def about(self, names) -> dict:
        """{name: {goal, last, cost, mode, models, stopped} | None} — what each named project is, without opening it:
        goal = the root's {state, done_reason, name, started} or None before it has one; `stopped` as it is told
        (`validation.told`), one that stood at the server's start held before its file says so (`Held.owed`).

        A loaded project's root state answers from its engine; everything else is PEEKED at on disk,
        because building an engine starts its dispatcher, and looking at a list must not set a graph
        running."""
        def _about(name: str):
            p, eng = self._peek(name)[1], self._engines.get(name)
            if p is not None:        # …an open one's as it stands: two writes in one tick of the file's stamp left a peek stale
                p = {**p, "stopped": told(eng.stops.paused() if eng else p["stopped"] or self.held.owed(name))}
            if p is None or eng is None or p["goal"] is None:
                return p
            r = root_of(eng.all_tasks())
            return {**p, "goal": r and {**p["goal"], "state": r.state.name,
                                        "done_reason": r.done_reason and r.done_reason.name}}
        return {n: _about(n) for n in names}


class Held:
    """THE PROJECTS THAT STOOD WHEN THE SERVER STARTED are held until their Start: the system starts nothing in them by
    itself (the author, 2026-10-29: «разве они не должны все в стопед переводиться автоматически»; PROJECT_CLOCK.md
    case 16). One durable fact, written on the project's stop record, and no question asked of its nodes: who would start
    what there is the dispatcher's to answer, and each copy of its answer missed a case it starts. Parties go on under it
    (`Stops.parties_rest`). The serving process's alone: a stdio MCP process builds engines on the same files. A project
    is not held while a process ALIVE NOW ticks it beside the server (`Clocks.beside_now`) — a dead one's tick or act runs
    nothing —: a hold on the shared file would stop that run. It stands all the same, so the server starts nothing in it
    meanwhile (`Stops.undecided`), and it is held once that run ends. Decided once a standing: before the server answers
    (`ProjectRegistry.hold_what_stood`), and where it could not be then, at each of its clock's passes (`Clocks.kept`) or
    at an act; owed till then, it reads held (`owed`)."""

    def __init__(self, names: set, beside):
        self.serves = _config.serves()
        self.since = time.time()
        # …name → since when it stands, not decided yet — None while a run beside has it: the records found at the start
        self.names = dict.fromkeys(names, self.since) if self.serves else {}
        self._beside = beside
        self._deciding = threading.RLock()           # …a pass and an act: a hold is never written over the act's Start

    def owed(self, name: str) -> dict | None:
        """The hold of a project that stands, not decided yet, as its record will say it — or None, a run beside having it."""
        return {"by": "system", "at": datetime.fromtimestamp(at).isoformat(timespec="seconds"),
                "why": HELD_AT_START, "hold": True} if (at := self.names.get(name)) else None

    def stands(self, name: str) -> bool:
        """Does `name` stand, its hold not decided yet?"""
        return name in self.names

    def beside(self, name: str, ended: bool) -> None:
        """`name` stands under a run in a process beside the server — listed as that run leaves it, no hold owed — or, that
        run `ended`, from now."""
        if self.serves:
            self.names[name] = time.time() if ended else None

    def settled(self, name: str) -> None:
        """`name` stands no more: its Start was given, a run beside having it still, or its hold is on its file."""
        with self._deciding:
            self.names.pop(name, None)

    def decided(self, name: str, eng: Engine) -> bool:
        """`eng` held where `name` stands, once a standing; False, and it stands on, while a run beside has it. A hold that
        cannot be written raises and leaves it owed: nothing of the project starts over it."""
        with self._deciding:
            if name not in self.names:
                return True
            if self._beside(name):
                self.names[name] = None          # …run, so not held: every reader is told so from now
                return False
            eng.read_the_old_mode_record()       # …what it hands the system decides the frame the gap is kept in
            eng.stops.keep_the_beat("the server was down" if self.names[name] == self.since else
                                    "the run beside the server ended", "the server's start")
            eng.stops.pause("system", HELD_AT_START, hold=True)
            del self.names[name]
            return True


#: the clock's period after a tick — the per-project monitor's (`Engine` check_interval)
TICK_S = 10.0
#: how often the clock looks for a wait written beside it (`Clocks.kept`) — a tick of the monitor's order
CLOCK_PASS_S = 10.0
#: …and how long after it starts its first pass comes: past a pass of a clock kept beside it, which lets the home's clock
#: go at the one that finds this server (`Clocks.keeps`)
CLOCK_FIRST_S = 15.0


class Clocks:
    """THE HOME'S ONE CLOCK over its registry (§12.2, Inv-5): no wait is bounded by whoever reads it. Each project whose
    clock must run with nothing of its run started (`_runs_by_itself`) is ARMED with when its earliest bound can pass
    (`Engine.bound_left`), read off its record — again whenever the record changes — and ticked then through its own
    path (`Engine.tick`): the monitor's tick, its signals stepped as its event loop steps them, then armed again. No
    thread per project: 96 per-project monitors over the author's 176 records cost ~38% of a core and 193 threads
    (2026-12-05). A read starts nothing; an act, the rest.

    ONE CLOCK A HOME, ONE TICKER A PROJECT. The home's clock is kept by its server while one serves it (`hold_the_home`),
    with none by the one process beside that holds the clock's lock (`hold_the_clock`) — a stdio `gfso mcp` with no
    server up —, which lets it go the pass it finds a server: the OS drops a dead holder's lock, so whichever ends, the
    clock goes on in one process, never in two (`keeps`). A project an act woke is ticked by its own run's monitor, each
    run its own entry on the record (`CLOCK_TICKER_KEY`): the home's clock leaves it to a run beside while that run's
    process lives and its own ticks come within a gap no tick leaves (`NO_TICK_S`) of this clock's unbroken watch
    (`beside_now`) — whoever ticked last —, and takes it the pass the last such run ends: at the server, as a project
    that stands again (`Held.beside`), unless the server runs it too. A tick never waits on a probe (`Engine.tick`), and
    two runs' timeouts of one visit land once (`loop._saved`). Kept on a thread of its own (`keeping`): the first pass
    `CLOCK_FIRST_S` after it starts, over every record — 6-13 s, too long to hold the door shut —, each after over the
    records written since and the ones a run beside ticks."""

    def __init__(self, registry: ProjectRegistry):
        self._reg = registry
        self._seen: dict[str, float] = {}       # name → its file's stamp at the last pass
        self._due: dict[str, float] = {}        # name → the wall time its earliest bound can pass
        self._beside: set[str] = set()          # the projects a run in a process beside this one ticks
        self._watched = self._awake = time.time()   # …last pass; watching since, unbroken
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()

    @property
    def armed(self) -> dict:
        """{name: the wall time its tick is due} of every project the clock bounds."""
        return dict(self._due)

    def next_in(self) -> float:
        """Seconds until the earliest tick due — inf where none is armed."""
        return min(self._due.values(), default=float("inf")) - time.time()

    def keeping(self) -> threading.Event:
        """The clock kept on a thread of its own, once a process — the server's, or a stdio `gfso mcp`'s — until the event
        returned is set."""
        if self._thread is None or not self._thread.is_alive():
            self._stop = threading.Event()
            self._thread = threading.Thread(target=self._keep, name="gfso-clocks", daemon=True)
            self._thread.start()
        return self._stop

    def _keep(self) -> None:
        """Pass after pass (`kept`), the first `CLOCK_FIRST_S` after the start, each after `CLOCK_PASS_S` or a tick due
        sooner."""
        wait = CLOCK_FIRST_S
        while not self._stop.wait(wait):
            try:
                self.kept()
            except Exception as e:       # one failed pass must not end the clock for the process's life
                print(f"gfso: a pass of the clocks failed ({type(e).__name__}: {e})", file=sys.stderr, flush=True)
            wait = max(0.0, min(CLOCK_PASS_S, self.next_in()))

    def keeps(self) -> bool:
        """Does this process keep its home's clock? Its server always; another only while no server holds the home and it
        alone of the rest holds the clock's lock — let go the moment a server is found."""
        if self._reg.held.serves:
            return True
        if home_served(data_dir()):
            let_the_clock_go(data_dir())
            return False
        return hold_the_clock(data_dir())

    def kept(self) -> None:
        """One pass, where this process keeps the clock (`keeps`): the records written since the last one and the ones a
        run beside ticks — a node not ended armed or not, a run beside that ended taken over —, the first over every
        record; the hold of every one that stands written, whatever is in it (`Held`); then every tick due. Where it does
        not, it forgets what it armed: the keeper's first pass reads every record."""
        if not self.keeps():
            self._due.clear(), self._seen.clear(), self._beside.clear()
            return
        if (now := time.time()) - self._watched > NO_TICK_S:    # …a host asleep, or the clock another's meanwhile
            self._awake = now
        self._watched, names = now, self._reg.names()
        for name in set(self._due) - names:     # …a project deleted while armed
            del self._due[name]
        self._beside &= names
        for name in names:
            if (self._seen.get(name) == (stamp := self._reg.stamp(name)) and name not in self._beside
                    and not self._reg.held.stands(name)):
                continue
            try:
                self._looked_at(name)
                self._seen[name] = stamp     # …only once looked at: a record that would not open is asked again
            except Exception as ex:          # one record unreadable leaves the others' clocks running
                print(f"gfso: {name!r} waits for the next pass, its hold and its clock ({ex})", file=sys.stderr, flush=True)
        for name, at in list(self._due.items()):
            if at <= time.time():
                try:
                    if not self.keeps():     # …a server came up mid-pass: its first pass is the next tick's
                        return
                    self._ticked(name)
                except Exception as ex:      # …a tick that raised (its record would not open): tried a period on, never
                    self._due[name] = time.time() + TICK_S   # at once, nor dropped — no write may come to rearm it
                    print(f"gfso: {name!r}'s clock did not tick ({ex})", file=sys.stderr, flush=True)

    def _looked_at(self, name: str) -> None:
        """`name` read this pass: left to a run beside that ticks it, taken over — standing again (`run_beside`) — where that
        run ended, its hold written where it stands, and armed or not where it holds a node not ended (`_armed`)."""
        if (beside := self.beside_now(name)) or name in self._beside:
            self._reg.run_beside(name, ended=not beside)
            (self._beside.add if beside else self._beside.discard)(name)
        live = not beside and self._reg.live_nodes(name, idle=True)
        eng = self._reg.engine(name, create=False, wake=False) if live else None
        if not beside and self._reg.held.stands(name):
            self._reg.held_where_it_stands(name)
        if eng:
            self._armed(name, eng)
        else:
            self._due.pop(name, None)

    def beside_now(self, name: str) -> bool:
        """Does a run in a process beside this one tick `name` — a ticker of its record a process that lives
        (`signin.alive`), its own last tick within
        `NO_TICK_S` of this clock's unbroken watch, so a host's sleep ends no run — whoever ticked it last?"""
        return any(alive(by) and time.time() - max(at, self._awake) <= NO_TICK_S
                   for by, at in self._reg.tickers(name) if by != CLOCK and by != THIS_PROCESS)

    def _armed(self, name: str, eng: Engine, after: float = 0.0) -> None:
        """`name` armed at its earliest bound, not before `after` seconds — its stop handed the probes that lift it
        (`probes_handed`) —, or not."""
        left = None if eng.running or not _runs_by_itself(eng) else eng.bound_left()
        if left is None:
            self._due.pop(name, None)
            return
        if name not in self._due:
            probes_handed(eng, default_agents())
        self._due[name] = time.time() + max(left, after)

    def _ticked(self, name: str) -> None:
        """`name`'s tick (`Engine.tick`), and its clock armed again."""
        eng = self._reg.engine(name, create=False, wake=False)
        eng.tick()
        self._seen[name] = self._reg.stamp(name)      # …its own tick's writes are no news
        # …never sooner than the monitor's own period: a tick that moved nothing must not come again at once — a refused
        # move, a probe that costs a call (critic: a refused orphan's ASSIGN logged 1086 refusals in 3 s)
        self._armed(name, eng, TICK_S)
