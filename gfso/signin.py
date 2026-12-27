"""Who a call comes from: one resolver for every door, and the local person's names, sessions and tokens.

A move is signed by a name its person owns, resolved here from the call's credential and never typed by the caller
(docs/notes/SIGN_IN.md): a page session signs as any name the person owns, a token as its one name; with no credential,
on a server bound to loopback and from a process of its own OS user, a page as the person, an MCP connection as the one
name its console took (`take`: its log-in, `user` among them), and any other client — an MCP connection that has taken none
too — signs nothing (`BARE`): it reads. A console's name and a token's sign in a project unless another live console
holds the name there (`within`), the door settling each call on its graph's. Everything is kept hashed in gfso's
state, so it
survives a restart; a process of the same OS user can read that state, and SECURITY.md says so.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import secrets
import sqlite3
import re
import sys
import time
import weakref
from contextlib import closing, contextmanager, suppress
from urllib.parse import urlparse

from gfso.config import (AGENT, CALLER, LEASE_HEADER, LOCAL_PERSON, LOOPBACK_NAMES, PERSON, PERSONS_NAMES, SYSTEM,
                         PRINCIPAL_RE, STANDING, Principal, agent_id, bound_beyond_loopback, caller_id, closed_launch_name,
                         data_dir, launch_conversation, launch_token, page_auth, protected, reserved_refusal)
import psutil

from gfso.adapters.storage import person as _person
from gfso.peer import ours as peer_is_ours, relayed as peer_is_a_relay
from gfso.roster import AgentRegistry

#: the page's session cookie
COOKIE = "gfso_session"
#: how long a one-time code from `gfso ui` opens the page
CODE_S = 300
#: names no person owns: the system, and the placeholder a verb signed by when it was given no name
NOBODYS = frozenset({SYSTEM, "person"})
#: the shapes the system's roles are named in — an executor's (`exec-1`, `<project>-exec-2`, `<project>-exec`), a validator's (`val-1`,
#: `ck-val-1`, `<project>-val`), a flag taken for a name (`--assignee`): a role the roster no longer holds is still one
SYSTEM_SHAPE = re.compile(r"^-|(^|-)exec(-?\d+)?$|(^|-)val([-\d].*)?$")

SIGN_IN = "sign in: run `gfso ui`"
_FRONT = ("this call came through a front (a name of its own, a bind past loopback, or a forwarding header), where "
          "every client arrives from this machine: a browser signs in with `gfso ui --host <front>`, a client sends "
          "its token (`gfso agent <name>`, then GFSO_TOKEN=<token>)")
_FORWARDED = ("forwarded", "x-forwarded-", "tailscale-")
_STRANGER = ("This gfso is closed to calls from outside its own user's processes: to read or to move, open a session — "
             "on its computer run `gfso ui --host <the name you reached it at>` and open the link it prints here.")
#: a call with no credential the door serves the page's empty shell alone, no data: a port forwarder's (a container's)
#: in every mode, and under `--protected` any call that is not the person's own process
STRANGER = Principal("", (), "stranger", "not this machine's user", None, _STRANGER)
#: the person's own page, admitted as this machine's user with no sign-in: it signs as his person-name — `user`, the
#: name his user-agents act as — never as an agent-name of his (`LOCAL_PERSON` is the owner, no name in a graph)
PAGE = Principal(STANDING.name, (STANDING.name,), "local-peer", "local-peer", LOCAL_PERSON)
#: a process of the person's own with no credential, no page and no name taken — a script, curl, `gfso run` from any
#: shell, an MCP connection that has not logged in: it reads, and signs nothing. The author, 2026-11-20: «только агент
#: который залогинился под именем user может писать в граф»; 11-21: «взятие имени и есть логининг агента в системе»
BARE = Principal(STANDING.name, (), "bare", "no credential", LOCAL_PERSON,
                 "a move signs as someone, and this call carries no credential: as the person, on his page (`gfso ui`) "
                 "or through an MCP connection logged in as him (`act_as(name=user)`); as a stream, through one "
                 "that took its name (`act_as(name=<name>)`) or with its token (`gfso agent <name>`, then "
                 "GFSO_TOKEN=<token>)")
#: …an MCP connection that has taken no name: it reads, and logs in by taking one (`take`)
UNTAKEN = Principal(STANDING.name, (), BARE.via, "no name taken", LOCAL_PERSON,
                    "this gfso connection has taken no name, so it reads and signs nothing: `act_as(name=user)` logs it in "
                    "as the person, `act_as(name=<name>)` as a stream of his")
#: where an MCP client's bridge reaches the server: the door a lease logs in at
MCP_PATH = "/mcp"
#: a stdio server's own lease, its connection's for the life of its process: it logs in by it as a bridge does by its own
PROCESS_LEASE = "stdio-" + secrets.token_hex(16)



def _hash(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def _state() -> Path:
    """The sign-in state's file, in a directory of its own: beside the graphs it was read as one, and `signin` stood in
    the project list with its delete offered (ui). A file an earlier build left there moves once, with its journal."""
    path, old = data_dir() / "signin" / "state.db", data_dir() / "signin.db"
    if old.exists() and not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        for tail in ("", "-wal", "-shm"):
            if Path(f"{old}{tail}").exists():
                os.replace(f"{old}{tail}", f"{path}{tail}")
    return path


@contextmanager
def _db():
    """The state file, made on first use, when the names already in this machine's graphs become the local person's."""
    path = _state()
    fresh = not path.exists()
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=10, isolation_level=None)) as db:
        yield _made(db, fresh)


def _held(query: str, *args) -> list:
    """What the state holds for a read, and nothing made for it: a lookup on a machine that never issued anything
    leaves no file behind (a read writes nothing)."""
    if not _state().exists():
        return []
    with _db() as db:
        return db.execute(query, args).fetchall()


#: the columns later builds added to the state: (table, column)
_ADDED = (("sessions", "host"), ("holds", "console"), ("holds", "conversations"))


def _missing(db) -> set:
    """The added columns this state lacks."""
    return {(t, c) for t, c in _ADDED if c not in {r[1] for r in db.execute(f"PRAGMA table_info({t})")}}


def _made(db, fresh: bool):
    # …a holding is its console's (`_console`): `lease` the digest of the connection that took it, `console` what it is
    # kept under, one holding a console, `conversations` the console's lineage (`carry_resumed`), a JSON list; `reach`
    # the projects a console's holding has worked in (`within`), one console per name and project
    db.executescript("""
        CREATE TABLE IF NOT EXISTS names (name TEXT PRIMARY KEY, person TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS sessions (hash TEXT PRIMARY KEY, person TEXT NOT NULL, made REAL NOT NULL,
                                             host TEXT);
        CREATE TABLE IF NOT EXISTS tokens (hash TEXT PRIMARY KEY, id TEXT NOT NULL, person TEXT NOT NULL,
                                           name TEXT NOT NULL, made REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS codes (hash TEXT PRIMARY KEY, person TEXT NOT NULL, until REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS marks (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS holds (lease TEXT PRIMARY KEY, name TEXT NOT NULL, person TEXT NOT NULL,
                                          via TEXT NOT NULL, since REAL NOT NULL, lost REAL, console TEXT,
                                          conversations TEXT);
        CREATE TABLE IF NOT EXISTS carries (at REAL NOT NULL, name TEXT NOT NULL, conversation TEXT NOT NULL,
                                            source TEXT NOT NULL, dest TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS reach (console TEXT NOT NULL, project TEXT NOT NULL, since REAL NOT NULL,
                                          PRIMARY KEY (console, project));
    """)
    if _missing(db):
        _migrate(db)
    db.execute("CREATE UNIQUE INDEX IF NOT EXISTS holds_console ON holds (console)")
    if fresh:
        db.executemany("INSERT OR IGNORE INTO names VALUES (?, ?)", [(n, LOCAL_PERSON) for n in _names_in_the_graphs()])
    return db


def _migrate(db) -> None:
    """The columns a later build added, looked at again under the write lock: every console's hook, shell and bridge
    open the state, so after an upgrade several open the old one at once, and an ALTER between another's look and its
    own failed it. A holding from before is kept under the console its connection's record names, else under its own
    connection; of two a console held then (two bridges of one console), its latest live one stays, as a re-log-in
    keeps."""
    db.execute("BEGIN IMMEDIATE")
    try:
        missing = _missing(db)
        if ("sessions", "host") in missing:
            db.execute("ALTER TABLE sessions ADD COLUMN host TEXT")
            # …and the sessions from before go: their cookie reached every port of 127.0.0.1, another account's too
            db.execute("DELETE FROM sessions")
        if ("holds", "console") in missing:
            db.execute("ALTER TABLE holds ADD COLUMN console TEXT")
            kept = set()
            for (h,) in db.execute("SELECT lease FROM holds ORDER BY lost IS NOT NULL, since DESC").fetchall():
                key = json.dumps(r["console"]) if (r := _record(h)) else h
                if key in kept:
                    db.execute("DELETE FROM holds WHERE lease = ?", (h,))
                else:
                    kept.add(key)
                    db.execute("UPDATE holds SET console = ? WHERE lease = ?", (key, h))
        if ("holds", "conversations") in missing:
            db.execute("ALTER TABLE holds ADD COLUMN conversations TEXT")
        db.execute("COMMIT")
    except BaseException:
        db.execute("ROLLBACK")
        raise


def _systems() -> dict:
    """The roster's names by kind: `external` a person's, every other kind the system's (an executor, a validator)."""
    return {a: c.get("kind") for a, c in AgentRegistry().list().items()}


def systems_name(name: str, systems: dict | None = None) -> str | None:
    """Why `name` is the system's and no person's to sign as (§10.1: one signs only a role one holds), or None: a name
    nobody owns, a role on the roster now, or a role's shape — a person never signs as a system role."""
    if name in NOBODYS:
        return "the system"
    if (kind := (_systems() if systems is None else systems).get(name)):
        return None if kind == "external" else kind     # …a person's on the roster, whatever its name's shape
    return "a system role's name" if SYSTEM_SHAPE.search(name) else None


def _names_in_the_graphs() -> set:
    """Every party named in this machine's graphs — a node's Del, a root's issuer, a signer in the log — that is not the
    system's, so every party there keeps a mover when the sign-in comes."""
    found = set()
    for f in data_dir().glob("*.db"):
        try:
            with closing(sqlite3.connect(f"file:{f}?mode=ro", uri=True, timeout=2)) as g:
                for q in ("SELECT assignee FROM tasks", "SELECT value FROM settings WHERE key LIKE 'issuer:%'",
                          "SELECT DISTINCT source FROM audit_log"):
                    try:
                        found |= {str(r[0]) for r in g.execute(q) if r[0]}
                    except sqlite3.Error:
                        pass          # a graph from before that table: nothing named there
        except sqlite3.Error:
            continue                  # not a graph: nothing named in it
    systems = _systems()
    return {n for n in found if PRINCIPAL_RE.match(n) and n not in PERSONS_NAMES and not systems_name(n, systems)}


def ready() -> None:
    """The state made where it is not yet — on a server's first start, when the names in this machine's graphs become
    the local person's."""
    with _db():
        pass


def _state_pending(db) -> dict:
    """What the person's rename would write in the sign-in state: rows per field, empty where it ran."""
    if db.execute("SELECT 1 FROM marks WHERE key = ?", (_person.MARK,)).fetchone():
        return {}
    return {f"{t}.name": n for t in ("names", "tokens")
            if (n := db.execute(f"SELECT COUNT(*) FROM {t} WHERE name = ?", (_person.OLD,)).fetchone()[0])}


def rename_the_person() -> dict:
    """The person's name of before 0.4.0, `agent`, written `user` in every graph of this home and in the sign-in state,
    once (`adapters.storage.person`): {database: rows per field written, or {"refused": why} for a graph left as it
    is}. Refused whole (`TwoParties`) before anything is written where the sign-in state, which every project shares,
    names `user` as another party: a role on the roster, a token, a name another person owns. A conflict or a failed
    write inside ONE graph refuses that graph alone — it stays unopened, its reason said — and the others go on: the
    server stopped whole on one graph's `user`, and crashed on one it could not write (critic over 2b8e97f)."""
    graphs, refused = {}, {}
    for f in sorted(data_dir().glob("*.db")):
        try:
            with closing(sqlite3.connect(f, timeout=10)) as g:
                if (n := _person.pending(g)):
                    if (why := _person.refusal(g, f"graph {f.name}")):
                        refused[f.name] = {"refused": why}
                    else:
                        graphs[f] = n
        except sqlite3.DatabaseError:
            continue                  # not a graph: no party in it
    state, held = {}, []
    if _state().exists():
        with _db() as db:
            state = _state_pending(db)
            if db.execute("SELECT 1 FROM tokens WHERE name = ? AND person != ?", (PERSON, LOCAL_PERSON)).fetchone():
                held.append(f"a token for `{PERSON}`, another person's")   # …his own is his log-in (`issue`)
            if db.execute("SELECT 1 FROM names WHERE name = ? AND person != ?", (PERSON, LOCAL_PERSON)).fetchone():
                held.append(f"the name `{PERSON}`, another person's")
    if not (graphs or state):
        return refused
    if PERSON in _systems():
        held.append(f"the role `{PERSON}` on the roster")
    if held:
        raise _person.TwoParties(_person.merge_refusal(", ".join(held)))
    out = dict(refused)
    for f in graphs:
        try:
            with closing(sqlite3.connect(f, timeout=10)) as g:
                if (n := _person.rename(g)):
                    out[f.name] = n
        except (sqlite3.DatabaseError, _person.TwoParties) as ex:   # read-only, locked past its timeout, raced
            out[f.name] = {"refused": f"not rewritten ({ex}); the graph opens once it can be written"}
    if state:
        with _db() as db:
            db.execute("DELETE FROM names WHERE name = ? AND EXISTS (SELECT 1 FROM names WHERE name = ?)",
                       (_person.OLD, PERSON))
            for t in ("names", "tokens"):
                db.execute(f"UPDATE {t} SET name = ? WHERE name = ?", (PERSON, _person.OLD))
            db.execute("INSERT OR REPLACE INTO marks VALUES (?, ?)", (_person.MARK, _person.record(state)))
        out[str(_state().relative_to(data_dir()))] = state
    return out


def names_of(person: str) -> tuple:
    """Every name `person` owns, the standing agent first: locally his (the user's agent acts for him)."""
    systems = _systems()        # …read now: a name the roster gave the system since is his no more
    own = sorted(r[0] for r in _held("SELECT name FROM names WHERE person = ?", person))
    return (agent_id(), *[n for n in own if n not in PERSONS_NAMES and not systems_name(n, systems)])


def own(name: str, person: str = LOCAL_PERSON) -> None:
    """`name` becomes `person`'s: a name a person registered (`register_agent`, a person's kind) or was issued. The
    person's own names are refused: they are his already, and no agent-name of his is born under them."""
    if (why := reserved_refusal(name)):
        raise ValueError(why)
    if PRINCIPAL_RE.match(name) and name not in NOBODYS:
        with _db() as db:
            db.execute("INSERT OR IGNORE INTO names VALUES (?, ?)", (name, person))


def issue(name: str, person: str = LOCAL_PERSON) -> tuple[str, str]:
    """A token for `name`, which becomes `person`'s: (its id, the token) — his own name's (`PERSON`) too, which a
    connection logs in by under `--protected`. Refused for a name no person may own — the system's roles (an
    executor's, a validator's) and the names nobody owns."""
    if not PRINCIPAL_RE.match(name or ""):
        raise ValueError(f"{name!r} is not a name a role can be held by: letters, digits, `.`, `_`, `-`, up to 64")
    if name != PERSON and (why := reserved_refusal(name)):
        raise ValueError(why)
    if (kind := systems_name(name)):
        raise ValueError(f"{name!r} is the system's ({kind}): a person signs as a name of his own")
    if name != PERSON:
        own(name, person)
    raw, tid = "gfso_" + secrets.token_urlsafe(32), "tok-" + secrets.token_hex(4)
    with _db() as db:
        db.execute("INSERT INTO tokens VALUES (?, ?, ?, ?, ?)", (_hash(raw), tid, person, name, time.time()))
    return tid, raw


def revoke(name: str) -> int:
    """Every token for `name` revoked; how many were."""
    with _db() as db:
        return db.execute("DELETE FROM tokens WHERE name = ?", (name,)).rowcount


def code(person: str = LOCAL_PERSON) -> str:
    """A one-time code that opens a page session for `person`, good for `CODE_S`."""
    raw = secrets.token_urlsafe(24)
    with _db() as db:
        db.execute("DELETE FROM codes WHERE until < ?", (time.time(),))
        db.execute("INSERT INTO codes VALUES (?, ?, ?)", (_hash(raw), person, time.time() + CODE_S))
    return raw


def redeem(raw: str, host: str = "") -> str | None:
    """The session a one-time code opens at `host` (the name the page asked, kept with it), the code spent; None for a
    code spent, expired or never written."""
    with _db() as db:
        row = db.execute("DELETE FROM codes WHERE hash = ? AND until >= ? RETURNING person",
                         (_hash(raw or ""), time.time())).fetchone()
        if row is None:
            return None
        session = secrets.token_urlsafe(32)
        db.execute("INSERT INTO sessions (hash, person, made, host) VALUES (?, ?, ?, ?)",
                   (_hash(session), row[0], time.time(), host.lower()))
    return session


def sign_out(session: str) -> None:
    """The page session ended."""
    with _db() as db:
        db.execute("DELETE FROM sessions WHERE hash = ?", (_hash(session or ""),))


#: the credential of a connection whose holding was refused (`held`): it signs as no one, whatever name it reads as
REFUSED = "none"


def _refused(lift: str, console: str | None = None, project: str | None = None) -> Principal:
    return Principal(agent_id(), (), REFUSED, "not signed in", None, lift, console, project)


def by_token(raw: str) -> Principal:
    """The principal a token stands for, or a refusal naming how to get one."""
    row = next(iter(_held("SELECT id, person, name FROM tokens WHERE hash = ?", _hash(raw))), None)
    if row is None:
        return _refused("this token is not one this installation holds (revoked, or another home's): "
                        "`gfso agent <name>` issues one")
    if (kind := systems_name(row[2])):
        return _refused(f"this token is for {row[2]!r}, now the system's ({kind}): a person signs as a name of his own")
    return Principal(row[2], (row[2],), row[0], f"token for {row[2]}", row[1])


def by_session(raw: str, at: str, ours: bool) -> Principal | None:
    """The principal a page session stands for where it is shown `at` a name, `ours` whether the connection is this
    server's user's — None for a session not held, or not good where it is shown: one opened at a front's name counts at
    that very name alone; one opened at a loopback name (or before names were kept) only at a loopback name and from a
    peer of ours — its cookie reaches every port of the name, another account's server too, and a front of the person's
    relays what it is given."""
    row = next(iter(_held("SELECT person, host FROM sessions WHERE hash = ?", _hash(raw))), None)
    opened = row and (row[1] or "").lower()
    if row is None or (at != opened if opened and opened not in LOOPBACK_NAMES
                       else not (ours and at in LOOPBACK_NAMES)):
        return None
    return Principal(agent_id(), names_of(row[0]), "session", "signed in", row[0])


def _a_reader() -> Principal:
    """What a call no process of the person's makes, with no credential, is served: the graph to read and no move (the
    author, 2026-11-16: «чтение графа - вообще по канону может быть во многих случаях публичной базой. это и есть
    прозрачность»; «ходы пускай и будут со входом») — a phone through `tailscale serve`, a device on the LAN, another
    account alike; under `--protected` nothing, the page's shell alone."""
    return STRANGER if protected() else _refused(_FRONT)


#: where a request's principal rides its ASGI scope once resolved: every door that asks of the one request reads it —
#: the MCP SDK runs a verb out of the request's context, handed the request, whose scope this is
KEY = "gfso.principal"


def principal_of(conn, link=None) -> Principal:
    """Who a request comes from, resolved once per request (`KEY`, `_resolved`); `link` its live connection (`link_of`),
    whose other end the OS is asked of once."""
    if (p := conn.scope.get(KEY)) is None:
        p = conn.scope[KEY] = _resolved(conn, link)
    return p


def link_of(receive):
    """The live connection a request arrives on, as the server holds it: the transport of its socket, which uvicorn's
    `receive` is bound beside (HTTP and both socket protocols, on asyncio's loop or uvloop's — whose transports are no
    `asyncio.BaseTransport`); None from any other server, whose every request then asks the OS anew."""
    try:
        t = receive.__self__.transport
        weakref.ref(t)
        closes = callable(t.is_closing)
    except (AttributeError, TypeError):       # …no server's transport here, or one no weak reference holds
        return None
    return t if closes else None


#: what the OS said of a live connection's other end, for that connection's life: keyed by the server's own object of
#: its socket, gone with it, never by the address alone — a port a closed connection freed can be another process's next
_PEERS: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()


def _of_peer(ask, conn, link):
    """`ask` (`peer_is_ours`, `peer_is_a_relay`) of the connection's other end, once per live connection."""
    at = (conn.client, conn.scope.get("server"))
    if link is None or link.is_closing():
        if link is not None:
            _PEERS.pop(link, None)
        return ask(*at)
    known = _PEERS.setdefault(link, {})
    if (ask, at) not in known:
        known[ask, at] = ask(*at)
    return known[ask, at]


def _resolved(conn, link=None) -> Principal:
    """Who a request comes from (its `headers`, `cookies`, `client` and `scope`): its bearer token or its page session
    where either names someone; else, on a server bound to loopback, the OS says whether the connection's other end is a
    process of this server's user (`peer.ours`): if so, asking a loopback name with nothing a front adds, a browser is
    the person's page (`page_auth`: `local-peer`, or `key`, where it signs in); a connection's lease the name it took
    (`held`), `user` among them; one that took none at the MCP door `UNTAKEN`, any other client `BARE` — both read
    only. A port forwarder's connection (a container's) is `STRANGER`, the page's shell alone. Every other call — a front's,
    the LAN's, another account's — is a reader (`_a_reader`): a front's every client arrives from this machine, so
    loopback says nothing there."""
    h = conn.headers
    auth, cookie = h.get("authorization") or "", conn.cookies.get(COOKIE)
    host = (urlparse("//" + (h.get("host") or "")).hostname or "").lower()
    bearer = auth[7:].strip() if auth.lower().startswith("bearer ") else None
    local = not bound_beyond_loopback()
    mine = _of_peer(peer_is_ours, conn, link)
    ours = not local or mine      # …past a loopback bind every peer is a client of the network, no OS user's
    # …one session rule on every path (`by_session`): a front of the person's own user relayed a loopback cookie
    # another account had lured off a port of 127.0.0.1 (critic)
    fronted = any(k.lower().startswith(_FORWARDED) for k in h.keys())
    # …a front that rewrites the Host to its upstream carried a loopback session as the person: what came through a
    # front is no loopback call of ours, whatever Host it names (critic)
    p = by_token(bearer) if bearer is not None else cookie and by_session(cookie, host, mine and not fronted)
    if p and p.signs_as:
        return p
    if not mine and _of_peer(peer_is_a_relay, conn, link):
        return STRANGER           # …a container's way to this machine's ports, an executor's code included (critic)
    if not ours or not local or host not in LOOPBACK_NAMES or fronted:
        return _a_reader()
    if p:
        return p                  # …a credential that names no one, from the person's own process: its refusal said
    if h.get("origin") or h.get("sec-fetch-site"):
        return _refused(SIGN_IN) if page_auth() == "key" else PAGE
    lease = h.get(LEASE_HEADER)
    at_mcp = any(str(conn.scope.get(k) or "").startswith(MCP_PATH) for k in ("root_path", "path"))
    return held(lease) or (UNTAKEN if lease and at_mcp else BARE)


#: the server's live bridge leases, raw (`/api/lease`), handed down by the server that holds them; None, or None from
#: it (a server up less than one lease grace, its bridges not yet beaten), not known — every other connection's holding
#: then counts as live
LIVE_LEASES = None


def _when(t: float) -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t))


def _console(lease: str) -> str:
    """What the holding of the connection of `lease` is kept under: its console — the stamp its live record names
    (`record_console`) — so every live connection of one console reads one holding, a new bridge and a pair alike (one
    console is one Del, §2.6); recorded under none, the connection is its own console, kept under its lease's digest.
    The lease stays the credential: unguessable, and a console's only through a live connection recorded under it."""
    h = _hash(lease)
    return json.dumps(r["console"]) if (r := _record(h)) and alive(r["bridge"]) else h


def _holding(lease: str | None, what: str, where: str = "") -> tuple | None:
    """`what` of the holding of `lease`'s console (`where` narrowing it); None where it holds none."""
    return next(iter(_held(f"SELECT {what} FROM holds WHERE console = ?{where}", _console(lease))), None) \
        if lease else None


def _live(key: str, leases: set | None) -> bool:
    """Is what a holding is kept under alive: a console while a connection recorded under it is; a connection recorded
    under none while its record's process is, else while the server's lease list holds it (`leases`, its digests), or
    no list is known yet."""
    if key.startswith("["):
        return any(json.dumps(r["console"]) == key for r in _records())
    alive = _recorded_alive(key)
    return alive if alive is not None else leases is None or key in leases


def held(lease: str | None) -> Principal | None:
    """The name the console of the connection of bridge lease `lease` took (`take`), as its principal — its `via` the
    connection that took it —; None where it took none. A holding lost to another console, made by a claim under
    `--protected`, or of a name no longer its person's is refused, never read as the person: the console was a
    stream's, and its moves are not his."""
    if (row := _holding(lease, "name, person, via, since, lost, lease")) is None:
        return None
    name, person, via, since, lost, took = row
    if lost:
        return _refused(f"this console took `{name}` at {_when(since)}, and another connection took it at "
                        f"{_when(lost)} while this one was silent: log in again (`act_as(name={name})`, or another name), "
                        f"or out (`act_as(name='')`)")
    if via == "claim" and protected():
        return _refused(f"under --protected a name is taken with its own credential: `act_as(name={name}, token=<token>)`, "
                        f"the token `gfso agent {name}` prints")
    if (kind := systems_name(name)) or (via != "claim" and not _held("SELECT 1 FROM tokens WHERE id = ?", via)):
        what = f"now the system's ({kind})" if kind else "no longer issued: its token was revoked"
        return _refused(f"`{name}` is {what}: this connection signs as nothing. Log it in under a name of yours "
                        f"(`act_as(name=user)`, `act_as(name=<name>)`), or out (`act_as(name='')`)")
    carried = _held("SELECT at, conversation FROM carries WHERE dest = ? AND name = ? AND at >= ? ORDER BY at DESC "
                    "LIMIT 1", _console(lease), name, since)
    how = f"acting as {name} since {_when(since)}" + "".join(
        f", carried here at {_when(at)} with conversation {sid} (`claude --resume`)" for at, sid in carried)
    key = _console(lease)
    return Principal(name, (name,), f"as:{took[:12]}", how, person, console=key, project=_last(key))


def _last(key: str) -> str | None:
    """The project the console kept under `key` last worked in (`_reach`)."""
    return next(iter(_held("SELECT project FROM reach WHERE console = ? ORDER BY since DESC LIMIT 1", key)), (None,))[0]


def within(p: Principal | None, project: str | None, claim: bool = True) -> Principal | None:
    """`p` on a call settled on graph `project`. A name is held per project, never across the server (the author, #108:
    «занятие имени идёт на проект а не на всю систему»): Del is one party per node (§2.6) and projects share no node,
    so the one conflict is another live console holding the same name in the same project. A console's taking reaches a
    project the first time it works there — acts or reads —, and keeps every project it reached; where another live
    console holds the name, it signs nothing — it reads, every move refused with the way in (§12.16) —, and a token's
    name alike. Not `claim`: the check alone, reaching nothing (a project being deleted)."""
    if p is None or not project or not p.via.startswith(("as:", "tok-")):
        return p
    other = _reach(p.name, project, p.console) if p.console and claim else _held_in(p.name, project, p.console)
    if other is None:
        return p
    return _refused(f"`{p.name}` is held in project {project} by another console since {_when(other[1])} "
                    f"(as:{other[0][:12]}): there it signs as that console alone (§2.6) — work in that console, or "
                    f"in a project it does not hold; the name frees there when that console logs out or ends",
                    p.console, p.project)


def _alive_set():
    seen = LIVE_LEASES() if LIVE_LEASES is not None else None
    return None if seen is None else {_hash(x) for x in seen}


def _held_in(name: str, project: str, but: str | None = None) -> tuple | None:
    """(lease, since) of a live console — not `but` — holding `name` in `project`, or None."""
    live = _alive_set()
    return next(((by, since) for key, by, since in _held(
        "SELECT h.console, h.lease, r.since FROM holds h JOIN reach r ON r.console = h.console WHERE h.name = ? AND "
        "r.project = ? AND h.lost IS NULL AND h.console != ?", name, project, but or "") if _live(key, live)), None)


def _reach(name: str, project: str, key: str) -> tuple | None:
    """The console kept under `key`, holding `name`, works in `project`: None where it holds the name there now — its
    reach, recorded the first time and marked as where it last worked each time it is not that already —, else
    (lease, since) of the live console that does. One that is gone yields the project; a console so yielded every
    project it reached has lost its holding (`held`)."""
    if _held("SELECT 1 FROM reach WHERE console = ? AND project = ?", key, project):
        if _last(key) != project:
            with _db() as db:
                db.execute("UPDATE reach SET since = ? WHERE console = ? AND project = ?", (time.time(), key, project))
        return None
    with _db() as db:
        db.execute("BEGIN IMMEDIATE")
        try:
            other = _claim(db, key, name, project)
            db.execute("COMMIT")
        except BaseException:
            db.execute("ROLLBACK")
            raise
    return other


def _claim(db, key: str, name: str, project: str) -> tuple | None:
    """Under the write lock: `project` joined to the reach of the console `key` holding `name`, or (lease, since) of the
    live console holding it there. A gone one's reach of it is dropped, its holding lost where none is left."""
    live, now = _alive_set(), time.time()
    for other, by, since in db.execute(
            "SELECT h.console, h.lease, r.since FROM holds h JOIN reach r ON r.console = h.console WHERE h.name = ? AND "
            "r.project = ? AND h.lost IS NULL AND h.console != ?", (name, project, key)).fetchall():
        if _live(other, live):
            return by, since
        db.execute("DELETE FROM reach WHERE console = ? AND project = ?", (other, project))
        if not db.execute("SELECT 1 FROM reach WHERE console = ?", (other,)).fetchone():
            db.execute("UPDATE holds SET lost = ? WHERE console = ?", (now, other))
    db.execute("INSERT OR IGNORE INTO reach VALUES (?, ?, ?)", (key, project, now))
    return None


def narrow(project: str | None, claim: bool = True) -> None:
    """The call under way, settled on graph `project` by its door (`within`)."""
    if (p := CALLER.get()) is not (q := within(p, project, claim)):
        CALLER.set(q)


def held_elsewhere(name: str, project: str, lease: str | None) -> bool:
    """Whether another live console than `lease`'s holds `name` in `project`: what the name owes there is that one's."""
    return _held_in(name, project, _console(lease) if lease else None) is not None


def holds(lease: str | None) -> str | None:
    """The name the console of `lease`'s connection took, whatever its holding reads as now; None where it took none."""
    return (_holding(lease, "name") or (None,))[0]


def live_holding(lease: str | None) -> str | None:
    """The name the console of `lease`'s connection holds still — None where it took none, or another console took it
    since (lost): what it owes is that console's now."""
    return (_holding(lease, "name", " AND lost IS NULL") or (None,))[0]


def take(lease: str | None, name: str, token: str = "", issued: bool = False, project: str | None = None) -> Principal:
    """The connection of lease `lease` logs its console in as `name` — the person's own (`PERSON`) or a stream's — from
    now until the console ends or logs out (`let_go`): the holding is the console's (`_console`), kept in the sign-in
    state, so every live connection of it signs as the name — a `/clear`, a new bridge, a pair of bridges, a server
    restart, a resume (`carry_resumed`) alike —, and the taking is recorded once with its person, its credential, the
    connection that took it and its time (Thm 11). Locally by default the person's own connection may take his name,
    or a name he owns or issued (`issued`: a node of `project` he assigned to it): his OS user is him already. Under
    `--protected` the name's own token is required. Taking another name re-logs the console in under it. A name is held
    per project, never across the server (`within`): the taking is refused only where the call is settled on a project
    (`project`) another live console holds the name in (§2.6). ValueError says why not."""
    if not lease:
        raise ValueError("this connection names no bridge lease: a console takes a name through `gfso connect`")
    if bound_beyond_loopback():
        raise ValueError("past loopback every call carries its own credential: launch the console with the name's "
                         f"token (`gfso agent {name}`, then GFSO_TOKEN=<token>)")
    if not PRINCIPAL_RE.match(name or "") or (name != PERSON and (why := reserved_refusal(name))):
        raise ValueError(why if name and PRINCIPAL_RE.match(name) else f"{name!r} is not a name")
    if (kind := systems_name(name)):
        raise ValueError(f"{name!r} is the system's ({kind}): a person's connection acts as a name of his own")
    if token:
        if (by := by_token(token)).signs_as != (name,):
            raise ValueError(f"this token does not sign as `{name}`: " + (by.lift or f"it signs as `{by.name}`"))
        via = by.via
    elif protected():
        raise ValueError(f"under --protected a name is taken with its own credential: `act_as(name={name}, token=<token>)`, "
                         f"the token `gfso agent {name}` prints at your shell")
    elif name == PERSON:
        via = "claim"
    elif name in names_of(LOCAL_PERSON) or issued:
        via = "claim"
        own(name)
    else:
        raise ValueError(f"`{name}` is not a name of yours: assign it a node first (its Del is yours to set, §10.1), "
                         f"or issue it (`gfso agent {name}`)")
    h, key, now = _hash(lease), _console(lease), time.time()
    with _db() as db:
        db.execute("BEGIN IMMEDIATE")
        try:
            took = _taking(db, h, key, name, via, now, token, project)
            db.execute("COMMIT")
        except BaseException:
            db.execute("ROLLBACK")
            raise
    if took:
        print(f"[gfso] connection as:{h[:12]} logs its console in as `{name}` ({via}), for {LOCAL_PERSON}", flush=True)
    return held(lease)


def _taking(db, h: str, key: str, name: str, via: str, now: float, token: str, project: str | None) -> bool:
    """Under the write lock: the console `key` holds `name` from now, by the connection whose lease hashes to `h` —
    whether that is a taking of its own (not one it already held) —; refused, writing nothing, where `project` is one
    another live console holds the name in."""
    mine = db.execute("SELECT name, lost FROM holds WHERE console = ?", (key,)).fetchone()
    took = mine is None or mine[0] != name or mine[1] is not None
    if took:
        db.execute("DELETE FROM reach WHERE console = ?", (key,))      # …a new taking reaches no project yet
    if project and (other := _claim(db, key, name, project)):
        raise ValueError(f"`{name}` is held by another connection in {project} since {_when(other[1])} "
                         f"(as:{other[0][:12]}), another console's: Del names one accountable party (§2.6), so in a "
                         f"project one console holds a name. Work in that console, or in another project — the name "
                         f"is held per project —, or close it: the name frees there when it ends")
    # …a taking of this connection's kept under another key than its console's now is superseded by this one
    db.execute("DELETE FROM holds WHERE lease = ? AND console != ?", (h, key))
    if mine is None:
        db.execute("INSERT INTO holds (lease, name, person, via, since, lost, console, conversations) VALUES "
                   "(?, ?, ?, ?, ?, NULL, ?, ?)", (h, name, LOCAL_PERSON, via, now, key, _launched_in(h)))
    elif took:                      # …a re-log-in under another name, or into one lost: a taking of its own
        db.execute("UPDATE holds SET lease = ?, name = ?, via = ?, since = ?, lost = NULL WHERE console = ?",
                   (h, name, via, now, key))
    elif token:
        db.execute("UPDATE holds SET via = ? WHERE console = ?", (via, key))   # …a claim, now with its token
    return took


def let_go(lease: str | None) -> None:
    """The connection of `lease` logs its console out: the name it took is free, and every connection of the console
    reads and signs nothing until one takes a name."""
    if lease:
        with _db() as db:
            db.execute("DELETE FROM reach WHERE console = ?", (key := _console(lease),))
            if db.execute("DELETE FROM holds WHERE console = ?", (key,)).rowcount:
                print(f"[gfso] connection as:{_hash(lease)[:12]} logged its console out", flush=True)


def end_connection(lease: str) -> None:
    """A connection's end: its console's name stays for the console's next connection; a connection recorded under no
    console is its own console, and its name goes with it — kept, it would stand forever where no lease list is known."""
    if _console(lease) == _hash(lease):
        let_go(lease)
    forget_console(lease)


def _launched_in(hashed: str) -> str:
    """The lineage a holding starts with: the conversation the taking connection's bridge was launched in."""
    return json.dumps([sid] if (sid := (_record(hashed) or {}).get("conversation")) else [])


def _join(db, key: str, sid: str) -> bool:
    """Conversation `sid` joins the lineage of the holding kept under `key`; whether there is one."""
    if (row := db.execute("SELECT conversations FROM holds WHERE console = ?", (key,)).fetchone()) is None:
        return False
    if sid not in (line := json.loads(row[0] or "[]")):
        db.execute("UPDATE holds SET conversations = ? WHERE console = ?", (json.dumps([*line, sid]), key))
    return True


def note_conversation(lease: str | None, sid: str | None) -> None:
    """The conversation `sid` a console is in now (its Stop hook's `session_id`) joins its holding's lineage: after a
    `/clear` the console's bridges still carry the id they were launched in, and a resume of the new one is the same
    party (`carry_resumed`)."""
    if lease and sid and _state().exists():
        with _db() as db:
            _join(db, _console(lease), sid)


def carry_resumed(lease: str) -> None:
    """A console resumed on a conversation of a holding's lineage carries that holding, with no new log-in: the party
    is the conversation, its process only the witness that it lives (§10.4) — so only where the holding's console
    process is dead (two live processes of one conversation are two parties, Del unique, §2.6) and this console holds
    none of its own — one it holds, the conversation joins (a bridge launched after a `/clear`). A holding lost since is
    carried as lost: it signs nothing and says the name was taken. The carrying is one act, said with the conversation
    and both consoles, on a row of `carries` no later act rewrites; moves keep the taking connection's `as:` (Thm
    11)."""
    r = _record(_hash(lease))
    if not (r and (sid := r.get("conversation")) and _state().exists()):
        return
    key = json.dumps(r["console"])
    with _db() as db:
        db.execute("BEGIN IMMEDIATE")
        try:
            if not _join(db, key, sid):
                for was, name, line in db.execute("SELECT console, name, conversations FROM holds WHERE console != ? "
                                                  "ORDER BY lost IS NOT NULL, since DESC", (key,)).fetchall():
                    if sid in json.loads(line or "[]") and was.startswith("[") and not alive(json.loads(was)):
                        db.execute("UPDATE holds SET console = ? WHERE console = ?", (key, was))
                        db.execute("UPDATE OR REPLACE reach SET console = ? WHERE console = ?", (key, was))
                        db.execute("INSERT INTO carries VALUES (?, ?, ?, ?, ?)", (time.time(), name, sid, was, key))
                        print(f"[gfso] conversation {sid} resumed: console {key} carries `{name}` from console {was}",
                              file=sys.stderr, flush=True)
                        break
            db.execute("COMMIT")
        except BaseException:
            db.execute("ROLLBACK")
            raise


def local_principal(mcp: bool = False) -> Principal:
    """Who a call with no server between comes from — the CLI's own path, a stdio server (`mcp`): the token in
    `GFSO_TOKEN`, else the name this console's bridge took; else, over MCP, the name the stdio server's own connection
    took (`PROCESS_LEASE`), none a connection that reads (`UNTAKEN`); and from the CLI a reader (`BARE`), as at the
    server's door: any shell runs it."""
    if (refused := launch_refusal()) is not None:
        return _refused(refused)
    raw = launch_token()
    return by_token(raw) if raw else held(console_lease()) or (held(PROCESS_LEASE) or UNTAKEN if mcp else BARE)


def launch_refusal() -> str | None:
    """What a console launched under the closed `GFSO_AGENT_ID` and no token runs instead, said at every client door
    (the bridge, the CLI, `gfso wait`, a stdio server): a name is signed by its token now, and taking the console for
    the standing agent would sign its moves as someone it was not launched as."""
    if (name := closed_launch_name()) and not launch_token():
        return (f"GFSO_AGENT_ID names a console no more: launch this console without it, and take the name in it — "
                f"`act_as(name={name})` over its gfso connection — or launch it with the token `gfso agent {name}` prints "
                f"(GFSO_TOKEN=<token>).")
    return None


def credential_header() -> dict:
    """The header a client's token rides in to the server (`GFSO_TOKEN`, set at its launch outside the agent), else its
    console's bridge lease: the name that connection took signs; none, the client reads (`BARE`). A console launched the
    closed way stops here (`launch_refusal`)."""
    if (refused := launch_refusal()) is not None:
        raise SystemExit(f"gfso: {refused}")
    if (t := launch_token()):
        return {"Authorization": f"Bearer {t}"}
    return {LEASE_HEADER: lease} if (lease := console_lease()) else {}


#: what a bridge is launched through, never the console itself: the bridge's own interpreter and launchers, and a
#: shell a client may start it by
_LAUNCHERS = frozenset({"gfso", "python", "python3", "pythonw", "py", "uv", "uvx", "pipx", "cmd", "sh", "bash", "zsh",
                        "powershell", "pwsh", "conhost"})


def _consoles() -> Path:
    return data_dir() / "consoles"


def _console_of(proc: psutil.Process) -> psutil.Process | None:
    """The console a bridge runs under: its nearest ancestor that is no launcher of it (the MCP client, Claude Code)."""
    return next((a for a in proc.parents() if a.name().lower().removesuffix(".exe") not in _LAUNCHERS), None)


def stamp(proc: psutil.Process) -> list:
    """A process as a record names it: its pid and start time, so a reused pid is not it."""
    return [proc.pid, round(proc.create_time(), 3)]


#: this process, as the record names who ticks a project its run woke here (`CLOCK_TICKER_KEY`)
THIS_PROCESS = stamp(psutil.Process())


def alive(stamped) -> bool:
    """Does the process `stamp` named still live?"""
    try:
        return stamp(psutil.Process(stamped[0])) == list(stamped)
    except psutil.Error:
        return False


def record_console(lease: str, bridge: psutil.Process | None = None, console: psutil.Process | None = None,
                   conversation: str | None = None) -> None:
    """This bridge's lease written under its console's process and its own, with the conversation it was launched in
    (`CLAUDE_CODE_SESSION_ID`): the name a connection of the console took is the console's (`_console`), so this
    connection signs as it, and a `gfso` call from that console's shell finds it (`console_lease`) and signs alike —
    one console is one Del (§2.6), its shell and every MCP connection of it; a console resumed on a conversation that
    took a name carries it (`carry_resumed`)."""
    try:
        bridge = bridge or psutil.Process()
        if (console := console or _console_of(bridge)) is None:
            return
        _consoles().mkdir(parents=True, exist_ok=True)
        (_consoles() / f"{_hash(lease)[:16]}.json").write_text(json.dumps({
            "console": stamp(console), "bridge": stamp(bridge), "lease": lease,
            "conversation": conversation or launch_conversation()}), encoding="utf-8")
    except (psutil.Error, OSError):
        return                    # …no console found: its shell signs as it did, by its own credential
    with suppress(sqlite3.Error):
        carry_resumed(lease)      # …a state locked past its timeout: the bridge starts, and the console logs in itself


def _record(hashed: str) -> dict | None:
    """The console record of the connection whose lease hashes to `hashed` (`record_console`), or None."""
    try:
        r = json.loads((_consoles() / f"{hashed[:16]}.json").read_text(encoding="utf-8"))
        return r if _hash(r["lease"]) == hashed and r["console"] and r["bridge"] else None
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def _recorded_alive(hashed: str) -> bool | None:
    """Is the connection whose lease hashes to `hashed` alive by its own process — its console record's bridge
    (`record_console`)? None where it is recorded under no console."""
    return None if (r := _record(hashed)) is None else alive(r["bridge"])


def _records():
    """The records of the live connections; one whose bridge is gone (killed past its own cleanup) dropped as read."""
    if not _consoles().is_dir():
        return
    for f in _consoles().glob("*.json"):
        try:
            r = json.loads(f.read_text(encoding="utf-8"))
            if not alive(r["bridge"]):
                f.unlink(missing_ok=True)
            elif r["console"] and r["lease"]:
                yield r
        except (OSError, ValueError, KeyError, TypeError):
            continue


def forget_console(lease: str) -> None:
    """The bridge's record, gone with it."""
    (_consoles() / f"{_hash(lease)[:16]}.json").unlink(missing_ok=True)


def console_lease() -> str | None:
    """The lease of a live bridge whose console is this process's NEAREST such ancestor (`record_console`) — a console
    started from another's shell is its own; of two bridges of it either, both signing as its name — or None: outside
    every console, or detached from it (a chain that no longer reaches the console)."""
    by_console = {tuple(r["console"]): r["lease"] for r in _records()}
    try:
        return next((by_console[s] for a in psutil.Process().parents() if (s := tuple(stamp(a))) in by_console), None)
    except psutil.Error:
        return None


def whoami(project: str | None = None) -> dict:
    """The principal of the call being served, as the page and a client read it: `name` its default signer, `kind` a
    person signed in or an agent acting for him, `how` its credential, `signs_as` every name it may sign as. Asked about
    a project, the way to sign in opens that project's page (`gfso ui <project>`)."""
    p = CALLER.get() or STANDING
    lift = f"sign in: run `gfso ui {project}`" if project and p.lift == SIGN_IN else p.lift
    # …`agent` the kind: the standing agent, or a console acting for the person under a name of his
    return {"name": caller_id(), "kind": "person" if p.a_page else AGENT if p.signs_as else "none",
            "how": p.how, "signs_as": list(p.signs_as), **({"lift": lift} if lift else {}),
            **({"projects": [r[0] for r in _held("SELECT project FROM reach WHERE console = ? ORDER BY since",
                                                 p.console)]} if p.console else {})}
