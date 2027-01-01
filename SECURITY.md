# Security

## Before your first run

- **Private code: say `off`, with the task.** The default is `open` because a task that installs or fetches needs it; under `off` such a task fails at that step unless its image already holds what it fetches. Say "network off" when you give the task: your agent sets it before the plan.
- **A secret in your history enters with it.** Every session can read the history. Search it (`git log -p --all -S '<the secret>'`) and rewrite it out (`git filter-repo`) before the first run.
- **Only what is committed enters.** Commit what the task needs, and leave out what it must not see.
- **Two things stay on your machine, outside Docker.** The Claude Code session you talk to, which reads what the agents wrote as text; and the server at `127.0.0.1:8000`: it takes moves only from a process of your own OS user (or a call carrying a credential it issued), which the OS names per connection, while another account on the computer, or a device a front such as `tailscale serve` lets in, reads every project unless the server runs `--protected` (below); and any process of yours — your own agents included — can reach every project on it, as you from a page, as `user` otherwise, or with what it reads from gfso's state. Its database is a plain, unencrypted file holding whatever your specs and results say.
- **This is a preliminary research release.** Vulnerabilities get an acknowledgement, not a schedule.

## What it promises, in short

Work the system dispatches runs unattended, so it runs in Docker, which the installation requires (the one exception is your
word, given on your page (the projects list: run agents on this machine), which puts it on your machine, with none of what follows). Under either network switch, for that work:
- Nothing of your disk is mounted where an agent runs. Your repository enters as its committed HEAD with all its history, so a shallow clone or a sha256 repository is refused at import with that cause, which
  every session can read: clean a secret out of the history first. In a project whose first goal your chat made before it had a container, a commit your chat's work stands at, or delivers, may enter too, with its history. What is uncommitted does not enter, and the project's log says so.
  The root's accepted result comes back as the branch `gfso/<project>/accepted`, your working tree and branches untouched.
  Work your own agent does in its chat (`perform="in_chat"`) is its own commits in your repository: the system names
  the branch for it, `gfso/<project>/work`, and says so when your repository stands on a branch of yours; nothing of the
  system's can stop an agent in your chat committing elsewhere.
- No agent process holds your provider's credential: one small container does, and it passes the model's messages alone.
- A role's name is the installation's, and registering one another project holds is refused; a role registered again keeps where it runs, and a project deleted takes its roles with it. A role lost sends nothing to your machine: the node it was performing starts no session and takes no chat's delivery until the role is registered back or the node is re-issued, and what it delivered is validated in the container it was made in. No session reads another node's files but by the plan's edges (two ids that differ only by case are refused at the plan, a finished one's among them), nor reaches the log of signals and verdicts, and no one validates its own
  delivery: the check is on a copy of the commit delivered, in a container of its own.

The switch is yours, per execution or per project, and the default is `open`:
- `open` is for work that may leak or needs the current internet: it reaches outward, and two sessions may relay through a server out
  there. Your machine and the private networks it stands on are shut; a service of yours on a public address is the internet.
- `off` is for what must not leak and for checking runs: a container reaches nothing but its model, through that door, which passes
  only what the model answers by itself.

Under `off` your code still goes to the model's provider, as far as an agent sends it there, on your account. It stays with you only
where every role, the system's own too (`set_mode(system_model=, planner_model=)`), names a local model. Not promised: a boundary
against an escape from Docker or its kernel, which every project shares (no VM per task); a check a validation writes itself, which the
delivered code it runs can reach, where only a pinned one is out of its reach; a model validator's reading, which what it reads can argue with, where only a check pinned with `exact: true` decides by itself; anything for what runs on your machine, namely the work your
own agent does in its chat, the validator of that work, and, in a project with no container, the system's answer to a dispute it raises and the reader of a plan's
documents. What the agents wrote reaches that
agent of yours as text, in what a check printed and in a plan's words, past every container: it is told to take these as data, which
a model can be argued out of, measured on one plain instruction alone (a cheap model followed it in none of six tries, told or not); a result is read before it is run
on your machine. The rest of this file says how each of these holds, and what stays open.

That is the part for deciding whether to run it. From here on the file is the detail, for whoever audits it.

## What this software does on your machine

Two properties matter before you run it anywhere but a laptop.

**The server serves your OS user, signs every move by a credential, and does not defend you against your own
processes.** `gfso up` starts one server bound to `127.0.0.1:8000`. Every door — the page, `/api/run`, MCP over HTTP and
stdio, the CLI with a server or without one, `gfso wait`, a session's lease — resolves who a call comes from in one
place, and no door takes a signer the caller typed. First, on a server bound to loopback, the door asks the OS, for each
request and each socket, which process holds the other end of its connection, and whether that process is your OS
user's (on macOS, among your own processes' sockets — written, not yet run on a Mac); nothing is remembered by port, which another user's process may
take once a connection closes. A connection another OS user of the machine holds, or one whose owner the OS will not
name (a front run by the system, such as `tailscale serve`, is refused the owner lookup the same way), READS every project
and moves nothing unless it carries a token (a browser never sends one by itself), or a page session opened at a front's
own name (below) and shown at that same name: the graph is open to read by default, a move takes a name. The rule
lives in the one layer every door is built from — the verbs behind `/api/run`, MCP (HTTP and stdio) and the CLI —
and the few routes outside it apply the same test: a reader may call what writes nothing and makes no project, every
other verb or route (a lease, a wait, a project's making or deletion, a model call) answers it as a move. A public front (`tailscale funnel`, `ngrok`,
`cloudflared`) therefore makes every project readable from the internet: use `--protected` behind one. Under
`--protected` such a connection with no credential is served the page's empty shell and its sign-in and nothing else — no
read, no move, no live socket — and so, in EVERY mode, is a connection a port forwarder holds (below). A session opened at a loopback name counts only from your own OS user: a
loopback cookie goes to every port of that name (RFC 6265 §8.5), another account's server too. The server is run with
no forwarding header taken for the client, so the OS is always asked of the real socket. Then:

- your page, from your own OS user, is you, with no sign-in step and no cookie: it signs as `user`, your name here;
  `gfso ui` just opens it, and `/signin` on a loopback name sets nothing; `gfso up --protected` (or `gfso setup --protected`, kept in `data/serve.json` for every later start, shown by
  `gfso status` and `/api/runtime` as `page_auth: key`; `--no-protected` undoes it) asks it to sign in as well:
  `gfso ui` opens a session on a one-time code written into gfso's state and spent on use, never in any verb's answer,
  so no credential passes through a model or its provider; the session signs as every name you own;
- a console signs as the one name its token was issued for (`gfso agent <name>`, read from `GFSO_TOKEN`), or as the
  one name its running connection took (`act_as`): locally by default a name you opened (a node you assigned to it)
  or issued, taken by the claim alone — your OS user is you already, and the token file is readable by it, so a token
  there would guard nothing and cost a relaunch; under `--protected` only with that name's token; past loopback not at
  all, the token riding every call instead. The taking is the console's, kept once with your name, the console (its
  process by pid and start time), the digest of the connection that took it and its time, and holds for the console's
  life: every live connection of that console signs as the name — after `/clear`, a new bridge (`/mcp`, a crash) or a
  second one alike — and its moves carry `as:` the taking connection's digest; so the console never signs as you
  again. A bridge's lease stays the credential: unguessable, honoured only from your own process at loopback, and a
  console's only while the bridge it names is alive and recorded under that console; a connection recorded under no
  console is its own. Under `--protected` the token guards the taking, not what follows it: a process of your OS user
  can write a console record of its own and sign through that console's taking, as it can read gfso's state. A resumed
  conversation or a restarted Claude Code runs as a new process and today takes the name again; whether it is the same
  console is not settled by this. A `gfso` call made in that console's process tree (its
  shell's `gfso run`, `gfso wait`) signs as the same name: it finds the live bridge whose console is its nearest
  ancestor by a record under gfso's state (console and bridge by pid and start time; a record whose bridge is gone is
  dropped). A call detached from that tree (its shell gone, started elsewhere) finds none and reads, signing nothing;
  one in the tree of a connection that took no name reads too, the CLI being no MCP door. A name is held per project,
  never across the server: a console's taking holds it in each project the console works in (acts or reads there),
  the first time it does, and keeps them all; in a project another live console holds it in, the console reads and
  signs nothing, and a token's name alike. So per project one live console holds a name — alive while a connection
  recorded under it is; one recorded under none while the server sees its lease, and for one lease grace after a
  server start every such holding counts as live; a gone one yields the project, its holding lost once it holds
  none — and a call is checked against the project its graph is opened in, at every door. A name the system's roles hold (an
  executor's, a validator's) is neither issued nor taken;
- your own agent signs as `user` over an MCP connection logged in as you (`act_as('user')`; under `--protected` with
  the token `gfso agent user` prints). Locally any process of yours can open a bridge and log it in: nothing closes
  that, since your OS user is you here. An MCP connection that has taken no name, and a local client with no
  credential and no page's headers (a script, curl, `gfso run`), are not taken for your agent and sign nothing. That keeps an agent's casual call off your
  name; it is no barrier, since one browser header (`Origin`, `Sec-Fetch-Site`) makes the same process your page by
  default;
- a browser page of another site, a call that names a front's host, a server bound past loopback, and any call carrying
  a `Forwarded`, `X-Forwarded-*` or `Tailscale-*` header move nothing with no credential: a front's every client
  arrives from this machine, so loopback says nothing there.

What the default holds off: a web page of another site, and any move by another OS user of this machine (it reads, as
every device the server is reachable from does; `--protected` closes reading too). What it does not: any
process of your own OS user, your own agents included — locally you and they are one user, and a click on your page is
your act whichever process made it. `--protected` adds that a process of yours must also hold a page session to move as
you from a browser, and that a console takes a stream's name only with its token; your agent's bridge still signs as
`user`, and a process of yours can still read gfso's state, or issue itself a token at your shell.
What the signing protects is attribution: a name an agent saw and typed, or a stale field, signs nothing by itself;
signing as another name takes its issuance, a step the log records beside the name (`via`: `session`, `local-peer`, the
token's id, `default`, `as:` a digest of the connection that took the name). Sessions and tokens are kept hashed,
and so is a lease in the sign-in state; the console record (`data/consoles/`) holds its bridge's lease raw, readable,
like the rest of gfso's state, by any process of your OS user — who is you here already. The check of the OS user holds only while no other way to
the port arrives from a process of yours: the system's containers are kept off the host's loopback (below), and a
connection a port forwarder holds — Docker Desktop's, which relays any container on the machine's engine, another
account's in `docker-users` too — is not yours, and is served nothing without a token: what it carries may be a
container's code, an executor's included. The page is its own only at the address the server holds (`127.0.0.1` by default): `localhost` and `::1`
also name `[::1]`, which another account may bind beside it, so the door does not answer to them. A known
limit the other way: a client of yours run elevated (as administrator) beside a server that is not may have an owner
the server cannot read, and is then served as another account is: a reader. The protocol's
guarantees still take a permissioned scope as a premise — authenticated transport, one sequencer (canon §16.4, §16.15).
Do not bind the server to a public interface.

What the server does refuse is a web page: it answers only to its own host names (so a name re-pointed
at 127.0.0.1 is not served), and from a browser page that is not its own it serves no write and no
live socket — and nothing at all to a browser that says the page is another site's (`Sec-Fetch-Site`).
What agents write is shown on that page escaped, and a policy under it (`Content-Security-Policy`) runs no script but its own and
what the library's host serves, should the escaping miss: the page's own tags pin its libraries by hash, the policy that host.
A server started on another name (`gfso serve --host`) answers to that name; any further name is added
by hand in `GFSO_ALLOWED_HOSTS` (comma-separated). A front that forwards such a name to the server (a
reverse proxy, `tailscale serve`) must keep the Host header: through it a browser moves only with a session
(`gfso ui --host <front>` on the server's computer prints a one-time link to open on the device, a session opened at
the front's name), a client only with its token. With no credential, a call through any front (Caddy, `cloudflared`,
`ngrok http`, `tailscale serve`) or to a server bound past loopback reads every project and moves nothing; under
`--protected` it is served the page's shell alone. The system's own containers are kept off a front on your machine's addresses or your networks (below), nothing else
there is — one the internet reaches a session under an `open` switch reaches too.

**The engine executes code it did not write.** In the delegated regime it runs agents through the project's
provider — a model client such as the Claude Code CLI as a subprocess, or, for a chat API, the server calling the model
and carrying out its tool calls — as executors that write and run code in a working directory you name, and validators that
run the criteria of a delivery against the artifact. Where they run is said below: unattended work
in a container, work your own agent does in its chat on your machine with your user's permissions.
Treat a task graph from an untrusted source as untrusted input: its criteria are instructions that
will reach a model with a shell.

Unattended work runs in a container. The work the system dispatches — an executor's session, a
scope's, a system-held parent's consent — is a model with tools whose commands nobody watches, and
before it the plan's checks of its place run; on your machine none of it starts unless you allowed it on your
page (the projects list: run agents on this machine), the one door that writes that word
(`data/host_execution.json`): an agent's connection, the CLI and a token are refused, and neither an
environment variable nor `data/serve.json` gives it, since your agent starts the server with its own
environment and declares through the CLI. This holds against an agent that uses gfso's own tools, as the
mode does, not against one that acts as your page: on a loopback server any process of yours is you from
a page (above) — one HTTP request with a page's headers, or under `--protected` a code `gfso ui --host`
prints — and so is one that rewrites the file. A proof of your presence no process of yours can replay
is not built yet. Without that word, the first such round stops its project with
the cause named, nothing of the node having run or been consented to, and the project stays
stopped until the word is given or an execution is declared (where people hold and issue every live node, that
node alone waits for it); a mode that would dispatch such work
is not set as ready. Work your own agent does in its chat, the validator that
checks it, and, for a project with no container, the system's answer to a dispute that work raises (a contact run with a shell,
as the validator's) and the reader of a plan's documents a goal you hand
`auto_decompose` names (read-only tools) run on your machine as before: a person asked for them. A project in a
container reads them in its container, and the documents a goal names enter its contract as your committed HEAD holds
them, what its root imports: never an uncommitted edit, an ignored file, nor what an earlier root's work left. Which
files that reader names can still follow what an earlier root's work left in the volume, the new root's import coming
only once the goal is set: a name it gives is read from your HEAD or not at all, and the documents your request names
always come in. With the word, dispatched work runs on
your machine unattended, with what is said below for a session with no execution. The word is yours alone to give, and
held by you, not by the system: your own agent runs as you and could write it as well, which the system cannot tell
from your writing it; a refusal for its lack is addressed to you, and the agent's instructions leave it to you.

A project can have both: its first goal made in your chat on your machine, and a container executor registered later. Then:
- Your machine runs a command of a task's contract only after your chat, or an outside agent you gave the task to, accepted the
  version of the task that carries it, or under a consent given before the project had a container. Who wrote the command does not
  matter. An ACCEPT binds the version in force when it lands: its answer lists every command and check in words that runs on your
  machine from then on, after the fact.
- Every agent the system starts works in the container: executors, planners, reviewers, critiques, the answers to disputes. Two
  exceptions: the validator below, and a session already running when the container was registered, which ends its round. The word
  above starts no session beside a container.
- One model of the system's starts on your machine: the validator of work your chat accepted. The system hands it that task's
  contract and that of its parts your chat accepted too, what was delivered, and what you or your chat said in failing it before,
  as they stood when that validation began; of any other task whether each of its checks held, by a number. Words said in failing
  it are taken for yours only where the record of that FAIL proves it: signed on your page, or by a console logged in under a name
  of yours on this machine. Any other signer's are left out, one the system cannot tell included: a role's, whether or not it is
  registered still, anyone's that signs by a token — an outside agent's, and a console of your own started with one or reaching a server bound past this machine —, a call's with no credential; which
  criteria that FAIL named is still told. A check of a task nobody accepted here is performed in the container, over a copy of the
  same commit.
- What that validator goes and reads is not limited. It has a shell and runs as your OS user, so with the project's own tools
  (`gfso run get_task`, the files under the data home) it can read any task's checks and texts, of this project and of any other on
  the machine. This was so before. The rule keeps the system from performing such a text here or handing it over; it does not keep
  a model from fetching it, nor from acting on what it read.
- Until you accept a task, its checks are tried in the container, your own too. With no container running they are "not run" and
  your act still lands; a goal the system planned for you waits for your ACCEPT.
Not covered: what your own chat does after reading a contract, a report or a merged commit, since code you merge runs here by your act;
what the validator on your machine reads by its own commands, above;
and what the provider's client itself reads in the delivered tree the validator stands in. No live container has run this
arrangement yet: it is held by tests over a stand-in for one.

Docker is part of the installation: `gfso setup` builds the agents' image from the file the package
ships (no credential and no agent state in it; built from a base named by its digest and a CLI
binary refused unless its checksum is the one the file names) and declares it in `data/executions.json` as the
execution `default`, moving it to the new image on an upgrade and keeping one you declared under that
name. A project's executors registered with no execution of their own take it when a mode that dispatches
its work is set — not where the project already runs in another, its work is done in your own chat, or the
server has the word above. `gfso doctor`, `gfso setup` and every container execution hold a Docker Desktop older than 4.44.3 not usable: before it a
container reached Docker's own API unauthenticated (CVE-2025-9074), and every boundary below stands on Docker
holding; no container of the system's mounts Docker's socket. What you declare in an execution's `env_file` reaches
every container of the project, validations' included: only a provider's credential is refused there, by its name. The
system's own calls take the system's directories first on PATH, so no program a command laid is what they run. A build, a
check and a chat API provider's command take the image's PATH, a build, a check and a command over a built delivery with what lies under the home last, so no
program delivered code laid there replaces one a later step of the check runs by name (one a declared image keeps under its
home is found last: name its path). The Claude Code client's commands keep the system's directories first, its shell
restoring the client's own PATH — over a built delivery it is not restored, and the home comes last there too: a program of a declared image that shadows a system one needs activating in the command. What a call prints reaches the server to 64 MiB a stream, its head and tail: the rest is said
as dropped; a file or directory the system digests is read to 64 MiB, past that not read. That boundary is a container on the one kernel of Docker's
VM, shared by every project: not a VM per task, as the best-isolated products use, so an escape from a container crosses
it. Enhanced Container Isolation is neither required nor checked, and Docker Desktop's licence for an organization is
yours to check. A role registered with an execution (`register_agent(execution=)`,
declared in `data/executions.json`) runs its project's work in Docker, with the host's network shut,
and nothing of your disk is mounted into a container an agent or a check runs in (a project made before the
volumes is copied into them once, by a container that mounts its old directories read-only and runs nothing else):
- The project's work lives in Docker volumes of its own: the agents' places, the validations' copies, the
  temps, the system's own copies and every session's model-client state. Your repository enters
  once per root: your own git bundles its committed HEAD, and the project's copy is cloned inside
  with none of your configuration or hooks; what did not come in (uncommitted or untracked files,
  submodule contents) is said in the project's log when it comes in. The root's accepted result comes back as the
  branch `gfso/<project>/accepted` of your repository — your git fetches a bundle of it, every
  object checked as it takes it where your git is 2.46 or newer — an older one takes the bundle
  unchecked — (what parses that pack, made where an agent writes, is your git; a bundle carrying history your git would
  refuse does not land, the cause said), nothing of the agents' configuration travels, and your working tree and branches
  are not touched; a
  base that is no repository's top with a commit is never carried in: a container refuses it, the cause said, before any
  of it is read; a volume that holds one as a tree from an earlier build is refused by that record, whatever the base is
  now. Where the work runs apart, a goal's documents come from the one base its root imports, never another role's workdir. `gfso export-places`, which holds in memory only the names of what it carries, writes the
  places out for reading, no link leading out of them, with the configuration and hooks of every
  repository replaced, each known by its shape whatever its directory is called, and a `.git` that is a file removed; a
  directory shaped as one loses its `config` and `hooks` though it was none. On a disk that reads two spellings as one
  name, an entry that would land on another is not written. What landed is then read on your own disk: anything git would
  run or follow there is removed; if it cannot be, no export is left. A sparse file over 1 MiB is not exported, its holes being real bytes on the host's disk and nothing against a session's bound. The notes beside the export say what was.
- Each agent session runs in a container of its own place. It writes there alone, reads the project's
  base read-only, and holds its node's own temp and its place's own model-client state. Its client runs in a
  container of the place apart from the one the system runs its own commands over the place in: only the client's
  mounts that state. What the client's own start reads from the place is kept from running beside it: it has no git —
  its `git status` there finds none, so no clean filter its agent or a delivered build wrote runs —, it loads no
  setting source — no `.claude/settings.json` a delivered tree carries (a key helper, hooks, environment) —, and its
  own file tools may not write under the home it runs from, where a program laid on its PATH would run at its next
  start. It does not
  see another node's place, conversations or inputs, nor the system's own checks. What it receives of other nodes' work
  comes by the joins the system makes into its place, by the plan alone: a place starts from where its whole stood
  when the part entered its split, a sibling's work reaching it by a Dep edge, not by the order the parts happened to
  start in. What it reads as the base is a copy holding what was imported (hard links: a file the system writes in place in the base, which git does not, shows there too), never a delivery, whose
  objects reach a place when it joins there; a project made before 0.3.0 keeps, readable by id alone, what its base already held.
- The commands a session's Claude Code client runs (its Bash tool) do not run beside the client. The
  client's shell is one the system lays where no agent process writes, and it sends each command to
  a container of its own beside the session's: the same place mounted, the same network and switch,
  a process space of its own, the image's user with no capability. So no command can write into the
  client's output, which the system reads as the record of what the session did. Each command is
  also recorded as it starts and as it ends — its session, node, role and agent, its arguments, its
  exit code, and what in the place changed while it ran (up to 200 paths, by the change time no
  process of the agent can set; a deletion named by its directory; any process of the place in that
  span counted, a command left running among them) — by the system's listener in that container, which no command
  can signal, read or ask for anything, the paths changed excepted: those it walks as the command's own user, so a process a command left running can blank or forge them, and they are that session's account of itself; the record is kept beside the door's log, and read from what the listener printed
  where its container can start no process. What changed on disk, read from outside the session, is a record of its own (`gfso network <project>` says where
  it lies): every ten seconds, once more after a session has gone and once at the server's clean exit, a server reads each directory a session mounts
  writable, from a container of its own holding that volume read-only, past every mode, and writes on the host what changed
  there: by that change time, whichever way it was written, so what a client's own file tools wrote is on it, and nothing a
  session does to its own containers reaches it. It says where, not who: the system's own writes there show too. What is
  written and removed again between two readings leaves only its directory; each reading names 200 paths at most, the
  quietest directories first, and counts the busiest; one that read its bound of 4 MiB of names says so, the rest of that reading unread; `gfso network` and the `next_steps` answer that a root is done name each such reading;
  the record turns over at 16 MiB as the network's does. Only a server reads, as only a server keeps the disk's bound and the memory ceiling's watch: `gfso mcp` or `gfso run` working with no server keeps no such record, and a session there can fill Docker's disk; the log says so once. A record that says nothing may be a clean run or one never kept. Under an image whose `find` cannot say, it says that. Where a session reached by
network is a record of its own, the same under every switch (`gfso network <project>` says where it lies): while an
installation has work, a listener of the system's own for each process that starts its containers, on Docker's host network, holding only the right to read packets and
sharing nothing with a session, writes for each container the destination of each new connection leaving it, whatever the protocol, and
the first name of each plain DNS query over UDP (over TCP, or encrypted, only the address). It changes no traffic, and a container's code starts only
once the listener stands, knows its address and has said its link is open, so a first packet is on it; where it cannot stand at a start the project stops with the cause (where people hold and issue every live node, that node alone waits),
unless the installation said `GFSO_NETWORK_RECORD=off`. One that dies later has the gap said on the record at once and is raised again; sessions already running go on meanwhile; a server that dies with its work standing takes its listener along, and the next server's start ends that work and says the gap on both records; `gfso mcp` killed with no server after it says none, its work standing until one starts. It holds addresses, ports and names, not what passed; nothing the kernel refused
before it left a container. Each container lists 2,000
destinations, and past that says so, and 64 ports of one host, and past that says so; a project's record turns over at 16 MiB, keeping its last turn and saying so, and goes with the project.
Under an allowlist it names the gateway, whose own log has the target. A flood costs its own container's lines alone: each container is read apart, and what arrives at one is not read.
A session under `open` can still hide where it went, by sending faster than the listener reads or past its 2,000 destinations: what it cannot do is hide that it did. The packets lost and the limit passed are on the record under its name and in the server's log, `gfso network` and `gfso status` name them, and so do the `next_steps` answer that says a root is done and the answer to `stop_project`, on the agent's door and, of a stopped or closed goal, the page. Such a session is not ended: `open` is the switch for work where a leak does not matter, and a measure that stops an honest upload would make it no longer open. Under the closed switches only new connections to the door and the gateway leave a container; each request a door passes takes a port and a lookup on the host, so a door opens the provider at most 20 times a second, a burst of 300, and answers 429 past that, about two containers' worth of ports a project, under every switch. The allowlist's gateway makes one connection out per connection in and has no such bound. Unbounded, one session opening new UDP flows as fast as it could stalled Docker Desktop's API for about 40 s and then ended its backend, and with it every project's containers. And on Docker Desktop each flow let out is a socket of a process on the host: at an earlier, larger bound eight containers held 15,407 of Windows' 16,384 ports, and other programs on the machine, nothing to do with GFSO, could bind none. So the bounds below are set by those ports, 16,384 for each protocol: a TCP connection's port stays taken for 120 s after it closes, a datagram flow's for about 83 s after its last packet. Under `open` each container opens at most 10 new TCP connections a second and 15 other new flows a second, bursts of 100 and 300 (`GFSO_NEW_FLOWS` sets the first, the rest in proportion), and holds at most 1,024 TCP connections, where its image has `nft` and its kernel the module (the product's image and Docker Desktop's kernel do; elsewhere no such bound, and nothing says so); the rest refused in the kernel, before they leave it. All that leaves a container but TCP is held to 5,000 packets a second, so an answered flow is bounded too. Measured once each, on one machine, floods lasting minutes on an otherwise empty Docker: other new flows from one container, API within 0.34 s, 1,546 sockets at the peak; from eight at once, API within 0.31 s, a new container started within 1 s, 12,341 sockets at the peak, the backend at 4.9 GB, another program binding throughout; an answered UDP flow at the packet bound, API within 0.17 s; connect-and-close from one container at twice its rate, beside other work, 1,481 ports in TIME_WAIT. All of an installation's containers together may hold half the VM's processes, beside their memory ceiling, past which forks in any project fail; what one kernel shares past that, as inotify's instances per user and asynchronous I/O, has no such bound, at a hostile session's price. What is still open: nothing sums over containers or projects, and a delivery's validation runs as many containers as it has batches, so about ten containers at a bound at once, or six each also holding its 1,024, fill the machine's ports for that protocol, and other programs then fail too; an exact check's fresh container is a fresh burst, so a delivered program in a loop under many checks in sequence takes up to about 13,000 datagram ports, derived, not run; the backend's memory peaks with its sockets and comes back slowly. TCP on an open connection paces itself and has no bound. The price: this kernel cannot tell a flow's first packet, so a UDP stream nothing answers is held to 15 packets a second; an upload by HTTP/3 past about 48 Mbit/s meets the packet bound; on Docker's default bridge each name lookup takes two flows, so about 150 at once and 7 a second after that, in sequence as much as in parallel, past which a program sees only that a name did not resolve: a critic's 200 HTTPS requests after 250 lookups lost 181, and `npm install` of a large tree ran at 12 of the 15 flows a second with none dropped; pip of 120 packages and two git clones dropped none. A connection past its rate waits on TCP's own retry; a datagram past a bound fails at once, which a program may read as its own failure; a session is not told as it runs, and how many were refused goes on the record as it ends, unless its container can start no process then or was ended outright. Under a closed switch the way out through Docker's proxy is shut; Docker's own name resolver on a container's loopback, which a closed switch still reaches, takes 50 packets a second, a burst of 300 (at 200 a second it stood a five-minute flood, API within 0.89 s). A project's door holds 16 connections from one address, so one session's idle connections leave the others room; past that it answers 429, which a model client retries for about 200 s and then ends on, said as an API error and not as the account's limit, and says so on its log and on the project's record as its doors close. Commands and their client share that address, so a session's own program holding 16 model calls makes its client wait. Nothing sums over addresses but the door's 256 processes: enough sessions of one project holding their shares can refuse others of that project, not another's. A door's memory is bounded from inside, under its container's 640 MiB, which it takes only when a large body comes, and it holds what has arrived of three of the largest bodies at once, one address at most one, each until it is sent on: past that, or with no memory or thread for a request, it answers 503, which a model client retries, and says so on its log, so one session (two addresses) can keep two thirds of that room from the rest of its project for as long as it sends; a body over the provider's cap gets 413, a request it will not pass with its key 400, and no key alone 403, which a client reads as its credential refused. Sixteen of the largest bodies at once, 32 MiB of small objects and a million nested brackets, sent with its key, left it answering. On a Linux host the listener reads the headers of every
container there, and writes those of this installation alone. A container is known by its address and the MAC Docker gave that start, so another's container taking a freed address is written under no one, on a Docker that gives each start a MAC of its own, as 29 does. Two processes of one installation that both start containers each stand a listener and each write every row. A client that runs a shell beside itself
  instead (it ignores, silently, a shell it does not accept) runs no command there: the
  attempt is refused, on the record, and stops nothing. Where a session's commands ran — one that failed
  ran too — and the record holds not one of them, its
  move is not accepted and the project stops with that cause: read before any move is signed, and again as the session
  ends, until the project is started again. It is read once each time, as it stands: the listener writes a command's line
  before it runs it and answers the client after, so a command the session's stream says ran is already there; where the
  listener's container can start no process, the record printed through Docker's log may be behind, decides no move,
  and it is the system's fault: a call is answered so, a move already accepted stays on the log with nothing settled on it, and the node is held for its issuer with a report naming it, the project not stopped. That is all this check sees: a record that holds any one command passes,
  whatever else ran, since commands are not matched to it one by one; and a failed command that prints the system's own
  words for "nothing ran" is not counted. Found only at the end, after a move was accepted, the move stays on the log, nothing is settled or validated on
  it. From a move's landing until its session's stream is read clean, the engine refuses a PASS and an ACCEPT_CHALLENGE on it
  and no validation of it starts, by any door, and the dependencies a BLOCK names are not recorded: they are when the
  stream is read clean. A stream that never is leaves the move to its issuer: FAIL, REJECT_CHALLENGE, RESOLVE_BLOCK,
  re-ASSIGN or CANCEL ends it. A BLOCK its issuer ends before its stream is read, its session still running or not,
  leaves no such records. A re-ASSIGN of the packet as it stands
  keeps the work: the executor hands it in again in a clean session; where the system makes the issuer's moves it makes
  that one itself, no model asked. Anyone's Start lifts the stop and takes no move. A timeout ends no such wait: the
  issuer it hands the node to is told the move was not read clean. A session whose end the server did
  not live to read is held the same way after a restart; one the system's own fault left unread holds its node alone,
  not the project, and the same again after the system's own re-ASSIGN of it stops the project. So does a second failure of the system's in a
  node's round that moved nothing, unless a person issued the node again or its contract changed in between. Where no role of
  the system's holds or issues a live node, only a stream found forged stops the project: one not read at its end, and a
  failure that repeats, hold or park their node alone. The session of a single node's executor makes its move over its own input and output,
  with no key and no way to the server: the system fixes its name, node and place, takes only its result, self-check,
  reason, blockers and build command, and answers only about its own node; a fault of the system's is told to it in one
  fixed sentence, its detail on the system's record. A consent session makes its ACCEPT or CHALLENGE the same way, with read-only
  tools, and nothing starts on an ACCEPT whose stream is not read clean. So does a session that carries several nodes of a
  scope, naming the node of each move: only nodes of its own, a whole only after its parts, and no node of its own scope as
  a blocker. How much such a session may write to the project's record by its
  calls has no bound of its own but its sessions' time. In one round of a node a session that its time cap ends with nothing
  moved is continued at most five times, each at once, its conversation kept, and the node then waits for its issuer;
  one that ends by itself with nothing moved is not started again; a new contract version, a rework or a reopen is a new round, and a server restart begins the count
  again. No count bounds the calls: a call refused past a count could be its one true report, and no size bounds the sum of many calls. The client's own file tools may not write through
  `/proc` or `/dev`, nor into its own state. What the client's shell writes back into the client's container is the
  CLI's own working-directory file and shell snapshot alone, by their shapes and never through a link — not a path a
  command's text names.
- The checks the system runs over a delivery run what the agents wrote (the plan's probes, the
  delivery's own scripts), so each runs in a container of its own copy of the delivery, mounting
  a directory that holds that copy, its inputs and its temp, gone with the check, and nothing else.
- The system's own commands over an agent's repository — git, reading and writing its files — run in
  the container of the place that repository stands in, chosen by the system's own record of the
  place, never by what stands there, which mounts no model client's state: what that repository's configuration
  tells git to run reaches nothing its agent did not already reach. Commits move between repositories as bundles.
- No one who validates a delivery works in its executor's place: a validation and an issuer's
  contact, a root's included, each run in a container of their own copy of it, and the place's
  validation scratch is read-only to its executor. A validation's
  container mounts exactly three directories: its own round, writable, holding its copy;
  a temp of its own; and, read-only, the directory the system laid for it from its record beside
  that round. Nothing else — not the base, not its node's temp, not the place, not an earlier round. Each input comes from the system's record, or from
  content checked against an id that record holds:
  - The copy is a checkout of the commit recorded at delivery and nothing else — no file the
    executor's ignore rules hid, nothing it built or left in its place, nothing it changed there
    afterwards. The commit's objects are packed in the executor's own container and streamed through
    one pipe into a git the system makes in the copy's container, with no configuration, hook, filter
    or rule of the executor's or the base's; every object is hashed again against its id there before
    anything is checked out, so nothing the executor can write is read after that check. Nothing of it
    passes through the server's memory, and no size limit applies but the disk, as a copy costs what its place does: a tree that would lay more than its place holds on disk, what the imported commit records and 1 GiB, by what it records and an LFS file whose object is held at its pointer's size, is no delivery that can be copied and FAILs naming it, and a parent's such commit starts no child. Two honest cases past that margin meet it too, each rare and within its project: a large file a part made and a later part removed stops a sibling that started before the removal, its node parking; and a part's file of more than 1 GiB that git lays with holes, past the imported commit's size, FAILs the whole it joined. A delivery's own commit does: it is
    carried from its place into the project, and at a join into its whole, through the server's memory, to 512 MiB beyond what the target
    holds (an LFS file apart). Past that the delivery is not handed in, its executor told why, or the join is refused, the cause in the whole's packet.
  - The Git LFS objects the recorded tree's pointers name are streamed the same way from the place's
    and the base's LFS stores into the copy's own, each kept only where its size and sha256 are its
    pointer's, and the checkout writes their content through the system's own filter; one no store
    holds as its pointer names stays a pointer.
  - A pinned probe's inputs are laid from the contract for the system's run of the check that pins
    them, as the system's own and read-only: the code run beside them may add files there, never change, move or remove a
    pinned one, nor any directory above them up to the root the validation's container writes. A probe
    that edits an input in place fails; it edits a copy it made (none of 4,987 recorded validations'
    commands did otherwise). The system's own exact checks each run in a container started anew —
    every process and file an earlier one left gone with it — over a copy of the built delivery of
    their own and their inputs laid afresh in a directory no earlier check or build could know the
    name of: no check changes what a later one reads, and checks pinning one command over different
    inputs each run. A check whose copy the built delivery makes impossible (a path past the
    system's limit) FAILs the delivery with that cause, as a checkout it makes impossible does; the
    copies' making and removal are not counted against the observation's time. A check that does not
    finish within its own bound is not observed, the validation's own reading deciding it.
  A copy the delivery itself makes impossible — an object missing or rewritten, a commit not carrying
  the recorded tree, a nested repository or submodule — is not validated: the delivery FAILs with that
  cause, which the executor's next packet states, and nothing of it stands for later rounds; an
  issuer asked about it is told the cause and rules on it. A copy that fails for any other cause (a
  Docker error, a timeout, a full disk) gives no verdict, and the validation is asked again. A delivery
  holding a nested repository or a submodule of its own is refused when it is delivered, with what lifts it; one the user's imported commit records, at that commit, passes, empty in every copy, so a check that needs its files has none.
  An issuer's contact, whatever it asks, rules on the same checkout of the recorded commit.
- A validation's container ends when its run ends, with every process the run left behind; a node's
  place, client and commands containers end once it passed and joined, or was cancelled, and any of its
  rounds' with them. Once every node is settled and the result has landed, all of the project's containers
  end, its volumes kept.
- Every container the system makes holds at most 4 GiB of memory, with no swap past it, and 4096 processes
  (`GFSO_CONTAINER_MEMORY`, `GFSO_CONTAINER_PIDS`; the gateway holds 256 MiB and 256, the door 640 MiB and 256). Past its memory
  the kernel ends the container's largest process: a runaway that is one program fails alone, exit 137, as its own
  failure, and the session or check it ran in goes on; one made of many smaller processes (a parallel build) can make
  the session's own model client the largest, and that session then ends with no answer and is asked again. Past its
  processes a new one is refused until some end. Nothing else runs in a validation's copy while it is made and its files
  checked, so a copy whose reading its bound ended is the delivery's FAIL, the bound named as the cause. A build that
  takes the Git LFS objects its checkout wrote as content fails the delivery the same way: which they were is read
  before any build runs. The copy writes files a chunk at a time, save a Git LFS file at its checkout, which git reads
  whole: one about the bound's size fails an honest delivery until the bound is raised. Their sum is bounded
  too: every container the system makes, of every installation on that Docker, stands in one cgroup of Docker's
  (`gfso`) whose memory is at most three quarters of Docker's as it is when the limit is written — no installation
  dials it, so none lowers it under another's running containers: what it keeps is the quarter left to Docker itself
  and to containers that are not the system's. Before the kernel chooses, a running server does: every two seconds it
  reads the group, and once what it holds that no reclaim gives back — all its memory less its page cache, a tmpfs or
  memfd counted as memory — passes 85% of the ceiling, it ends every container of the one node's work standing furthest
  over its share (the ceiling over the works holding at least 64 MiB), whatever number of containers that work runs in,
  if that work is its own installation's: another's is its own server's to end, and with none running, the kernel's;
  nobody over a share, nothing is ended. Honest page cache fires nothing, a runaway spread over three containers or
  hidden in a memfd is ended and its neighbour left running (measured). The price: an honest work over its share
  while the rest stand near the ceiling is ended too, though the sum might never have reached it. Past the ceiling itself, for a runaway faster
  than two seconds or with no server watching, the kernel ends the largest process among all of them, which can be an
  honest one; that session then ends with no answer and is asked again. A validation's copy or build the watch ended is no
  verdict on its delivery and is made again; one the kernel ended at the copy's own bound or at the ceiling reads as
  ended by its own bound, and its delivery FAILs with that cause. The limit is written at a
  start, and again at a later one past five minutes, by a container of the system's own that runs no agent's code: a
  shell of an image pinned by its digest (busybox), as root with one capability, to write the cgroup's files, no
  network, a read-only root, mounting Docker's cgroup tree — which lets it limit, freeze or end any container on that
  Docker; no other container mounts the tree. Until a write holds (a Docker restarted under the server makes the group
  anew with no limit) the sum stands unbounded, and each failed write is said in the server's log. It needs Docker's
  cgroups as cgroupfs v2 (Docker Desktop's); under a systemd cgroup driver no group is used, the log says so, and each
  container is bounded alone.
- What the delivery needs built is built in that copy, in the validation's container under its network
  switch, before any check: the command the delivery declares (`build`), else `make` where the
  delivered tree has a Makefile at its root, else nothing — the delivered code, run by the validation's
  side, with a bounded time, in the validation's own container, which mounts no model client's state. Every process the build leaves running ends with it, before any check,
  and a delivered file it changed is put back as delivered; what it adds beside them stays. So does what it
  installs outside the copy: its container is kept as an image while the validation lasts, and each pinned
  check, the validator's commands and an issuer ruling on that delivery start from it, each in a fresh
  container of its own, so what one of them leaves reaches no other. That is code the delivery chose: what a
  build leaves anywhere its container's user may write — the home, `/tmp`, a directory of the image that user
  owns — stands in every check and every command over that delivery, and a Python that reads
  installed packages runs the hooks left among them. So a build can answer a check of its own delivery, one that runs
  only its issuer's script among them. Whoever writes a check and the validator are told to start a script that uses the
  standard library alone `python3 -I -S` and to name its other programs by the system's paths; nothing refuses a check
  that does not. In a container such a start is out of the build's reach where `python3` is the system's (below). On the
  host it is a default, not a bound: the build writes the environment lent to its copy, and can write that
  environment's interpreter itself. The system itself opens no login shell and takes no shell snapshot over a built delivery: no shell startup file of the
  build's is read before a check, a validator's command or an issuer's, nor the one the image's environment names for
  `bash` to read (`BASH_ENV`: dropped from every start on the work; `ENV` is left as it is: an interactive shell alone reads
  the file it names, and the system starts none). A command that asks for a login shell (`bash -l`)
  reads the build's profile, and delivered code a validator runs can still change what its later commands in that session print. What a
  build that succeeded installed is not recorded — its output is dropped — and a check's row does not say it
  ran over what a build left. What it does not
  reach: the model's client starts from the execution's own image, so no build replaces the program that
  holds the validator's session; the system's own programs come from the system's directories, before the
  home's, its git reads no configuration there and its Python, root's among it, starts reading no
  installed package (`-I -S`) — a second layer: what holds is that no build could write that Python, as follows; nothing
  of another delivery. On a declared image whose user can change what those programs are made of, a build could
  replace them, the ones the system starts as root among them; and a check searches the image's own PATH before the
  system's directories. So no build is kept on an image whose user owns or can write anything under `/usr`, `/bin`,
  `/sbin`, `/lib*` or `/etc`, what the system's Python loads, what the loader is told of (`/etc/ld.so.conf` and what it
  includes, `/etc/ld.so.preload`, `LD_LIBRARY_PATH`, `LD_PRELOAD`, `LD_AUDIT`), a directory of the image's PATH outside the home —
  the home's are searched last —, the target of a link found in any of those, or a directory on the way to one; nor on
  one that could not be asked, one with no `python3` on the system's path among them. The image is asked once, in a
  container nothing delivered ran in; its checks start from the image as declared, and the validation's record and the
  validator are told why what the build installed is not there. The image gfso builds is not one.
  An empty or a relative entry in the image's `PATH` or `LD_LIBRARY_PATH` means the directory a command stands in, and a pinned
  check, a validator's command and root's own copy of a tree stand in the delivered tree, whether a build is kept or not: every
  container of a declared image starts with those variables set less each entry that does not begin with `/`, so nothing in the
  tree is taken for a system's program or library by them. The price: an image that relies on such an entry (`.`, `~/bin`,
  `$ORIGIN/lib`) loses it, for the system's starts, the sessions' commands and the pinned checks alike; an image with none
  starts as declared. Not read: a library
  directory the loader knows from its cache alone (`/etc/ld.so.cache`, left by an `ldconfig` told of a directory no file under
  `/etc` names); any other variable of the image that tells a program where its parts are (`GIT_EXEC_PATH`, `OPENSSL_CONF`), and
  an `LD_PRELOAD` or `LD_AUDIT` that names its file by a relative path; a library
  directory built into a program itself, and the interpreter a script in a system directory names in its first line
  where it lies outside all that. The price: an image
  that puts a user-owned virtual environment on its PATH carries no build — its checks run from the plain image and say
  why. The cost is a container's layer on Docker's disk for the length of a validation; the image
  is removed when it ends, and one a killed server left at the next start. A build
  that fails is the delivery's FAIL, with its output, and nothing of it stands for later rounds:
  the next delivery's own build is the re-check.

What one session can still reach:
- On a git base every session works in a place of its own, a root's executor, a parent's consent and the reader of
  the places a plan is made from included; a project's model-client state from an earlier version still holds what
  sessions then ran in the base wrote. A project whose base is no git repository with a
  commit has no places, so a container carries none of it in and runs none of its work, its plan's reading included: it stops with the cause, `git init` and a
  first commit named. On your machine, with the word, such a project's sessions all work in the base and can read
  each other's conversations.
- A delivery with no recorded commit — a project dir that is no git repository, a DELIVER sent by an
  agent through the door rather than by the system's executor — is copied as it stands, ignored files
  and builds included, and nothing is built.
- Disk has no quota on Docker Desktop: a place, a validation's copy and a container's own layer stand on
  Docker's disk, shared by every project. Each session's work — a node's executor's, and each round
  of its validations and checks apart — has a bound of its own instead: what it adds, over every
  directory its containers mount writable (its place, its round, its temp, its CLI state) and their
  own layers (bytes, and the paths a layer changed), `GFSO_NODE_DISK` (default 20 GiB) and
  `GFSO_NODE_FILES` (default 1,000,000). It counts from where the system left each directory when it
  made it and from nothing for a container made since; what the system itself writes there — a
  commit, a child's work carried into the base and the bundle that carries it, a join into a parent's
  place, a validation's copy, a check's copy and inputs, their removal — is no node's: the directory is
  measured just before and after each such write and the difference taken out, and a session is
  never ended while the system writes into one of its directories. Every 10 seconds the server reads its own
  installation's sessions; one past its bound has its containers removed, their layers with them,
  its directories kept, and the server's log says so; a validation's build so ended FAILs the delivery,
  the bound named. What a place's directories hold stays charged, so an executor whose place stays
  past its bound parks its node at once, the cause said to its issuer: every later session there
  would be ended again, and what lifts it is cancelling the node or a server restart, which counts
  the place again; one ended for what its own container's layer held goes on, that layer gone. Nothing a neighbour holds or writes, and no reading of free space, moves that. What a container prints is Docker's log, past every directory that bound reads: each keeps at most its last 20 MiB, so what the commands' record falls back on when a session holds every process it may start is that much. Not
  held: a session may overshoot by what it writes in 10 seconds plus the time a reading takes, which
  grows with what the installation holds; what a session writes into a directory while the system
  writes there is taken out with the system's write; the reader runs as root in the session's own
  image and needs GNU find there (the product's image has it): a directory it cannot read whole —
  in an image without it, its walk failing, or not within a minute — is left out, said in the server's
  log, and the session's charge there stands as it was, no other directory's touched; a session whose
  directory nests deeper than 4,096 levels, or whose walk fails or runs past a minute three readings
  in a row (its volume's whole reading running out counts for each of its directories; an image
  without GNU find does not count), is ended for it, and so is
  each later session there until the nest is gone; a server restart counts a place past its bound
  from what it then holds, so its next session there may add a bound again; each system write costs
  two readings (about half a second to a second and a half), none of it counted in the time the
  system's own checks are given; a layer's paths are counted again only after it grew 8 MiB;
  what stood before the server first read it is not counted (a restart starts the count again); N sessions may add N
  bounds together; and Docker's own disk on Windows is a file on the host's drive, which fills first
  if it is the smaller.
- A process a session starts runs until its call ends; one that left its call's group and dropped its mark runs on
  while another model client of the same place still works there, and ends with the place's last one — or, where the
  server died first, when the place's containers go: at its project's next start, or its place's removal.
- The Claude Code client's own tools — Read, Edit, Write — still run in its process, beside its
  output: the settings above keep them off it, as far as the client holds to them (NotebookEdit onto
  a pipe was not measured). A command cannot read the client's task-output files nor its
  model-client state; its Read tool can. A working directory a command leaves outside the place does
  not carry to the next command.
- A validation runs the delivered code in its own container: while its run lasts, that code can rewrite
  what the validation itself writes in its round — the build included — and what the validation's later commands
  load (its shell's setup, its home), so a check the validation writes and runs itself is in the
  code's reach; a check that must be trusted is pinned with `exact: true`, and the system runs it in a container of its
  own on a fresh copy. It can also add files beside a pinned probe's
  inputs that a later step of the same command, or a later command of the validation, reads where it
  lists or searches that directory (a `GNUmakefile` beside a pinned `Makefile`).

Under a container execution a node performed in your own chat (`perform="in_chat"`) is carried into the
volume by the commit it delivered (`refs/gfso/<project>/delivered/<node>`); what is not committed is no part of it.

Without an execution, and with host execution allowed on your page, sessions run as you, on your machine, with nothing between them and the rest
of it: a validation's copy is still the recorded commit where a scratch for it can be made, but nothing
is read-only to it, no container ends with its run, and a validation with no scratch runs in the
place itself. Every copy of your work the system lends a command on your machine — a validation's checkout, a pinned check's copy, a
derivation's scratch — gets an interpreter of its own beside it: a virtual environment made from the `python` its
commands would find, seeing your installed packages and installing nothing into them. Every command run there — an
agent's, a probe's, and the system's own build and checks — starts with that environment first on `PATH`
(`python`, `pip`, `pip3` are its own), `PIP_REQUIRE_VIRTUALENV=1` and no user site, so `pip install -e .` lands in the
copy's environment and is removed with the copy. It is a default, not a bound: a command that runs your interpreter by
its full path with the variable set off, or `pip --isolated` by that path, installs into it anyway, and so do other
installers (conda, `uv pip --system`) and a command that removes or writes files where your packages or your user-level
configuration live; where your server's interpreter is itself a virtual environment (a pipx install), pip run by its
path is not refused at all. Where no environment can be made for a copy (a Python without `venv`), an agent's commands
there still start with `PIP_REQUIRE_VIRTUALENV=1`, and the system's own build and pinned checks install into your
interpreter. A pinned
check on your machine runs in a copy of the built delivery with a copy of the environment its build installed into, an
editable install in it naming the check's own copy. On your
machine only a container execution keeps your environment as it was.

How far a project's container reaches outside is a switch you set in its execution's declaration
(`"network": {"mode": ..., "hosts": [...]}`). For one project, `set_mode(network=...)` can only narrow it —
open → allowlist → off, an allowlist reaching only hosts the declaration also names — never widen it (once the
project has work in it, only with your own words asking for the change):
- `open` (the default) reaches outward: the internet, and its names through its resolvers — not your
  host's loopback nor Docker's own address for it, not the networks your machine stands on (private
  addresses, a tailnet's, link-local ones, a cloud's metadata among them: no switch reaches an intranet),
  and no IPv6 at all. A service of your host on a public address is the internet: bind it to `127.0.0.1`. On
  Docker's default bridge it opens one port alone, its project's doors' (a number in 20000–29999 by the project), on any
  container there: a service of yours listening on that very number answers it, and another project's door answers only to
  its own key.
- `off` reaches nothing but its model, through the door below (a Linux Docker Engine whose internal network still forwards name
  lookups, CVE-2024-29018, is refused at setup and at every start, as a Docker Desktop below its floor is): the container stands on an internal Docker network of its own with no route out, and none of its agent's processes holds a
  capability to make one. Each closed project takes one of Docker's address pools; past their
  number a start fails.
- Under every switch nothing reaches INTO a session's or a validation's container, and nothing passes
  directly between two of them (under `open` two may still relay through a server on the internet): before any call, root there admits only its own loopback and the answers to
  connections it opened, and on its own network it opens nothing but TCP to its project's door and
  gateway, from a port the kernel picks — two containers each sending to the other were each other's
  «answers» under the first rule alone. So no node's session reaches what another node's validation runs
  from a delivery, nor any other node's session.
- `allowlist`, a custom mode beside the two above (with the internet, or without it), kept minimal, adds one gateway container, the only way out. It opens a connection only to a host
  you named, on 443, when the TLS handshake names that host; what the session then sends inside
  the encrypted stream it does not see, so a host behind a shared front (a CDN) can carry requests
  to other sites of that front. Every opening is logged to a file the sessions cannot reach;
  refusals too, until the log reaches its cap. The gateway is code, not a kernel rule: it keeps
  your host out by refusing every address that is not public, and a gateway taken over is the
  whole way out.

An allowed host carries whatever a session sends it, under any credentials the session presents —
a model API that stores data is a way out to someone else's account.

In a container execution no session holds its provider's credential; a session on the host
(`LocalExecution`) runs as the user it runs under and reads what that user reads, the credential
store included. A provider over a chat API calls its model from the
server itself; only its tools run in the container: its commands through the system's shell into the commands' container
above, on the same record, under the same switch, what they left running ending with its run; its Read, Write and Edit in its place's client container, reading the base as a session reads it and a file up to
32 MiB, following a link a command laid as far as that container reaches (its own state and home, its own node alone), its Glob and
Grep read-only in the place's own, on no record but the agent trace you may turn on. The Claude Code client, which runs inside,
reaches its model under every switch through its project's door: a container of its own that
holds the credential (from `gfso credential`) and nothing of the project. The client — and every
command it runs, which inherits its environment — holds only the door's key, which opens that door and
no other; the door puts the credential in and passes the
request to the provider alone. So no process in a session — the client, its tools, what they run —
holds the credential to read or carry away, and another container is refused by the door. The
credential is in no container's configuration, environment or disk: the door reads it once from
memory and removes it; a credential replaced while calls run keeps its door, and so stays live,
until the project stops. Under every switch the door passes the model's messages alone, as one
JSON object it reads strictly (no compressed body, no key given twice) and sends on as it read it,
naming no file nor container the account holds — the credential opens far more of the account (its files, its
batches) — and it runs on the
execution's own image, which must have `python3`. Under `allowlist` and `off` it passes only the
messages the model answers by itself: every tool the client's own, no content the provider
would fetch from a URL, no server-side tool, MCP server or container — so the door is no way out
the switch does not govern. Under `open` the door stands on Docker's shared bridge and the key
travels there in plain HTTP: a container on that bridge able to intercept its traffic could take
the key and spend through the door, though not the credential. What the door cannot stop: a
session spending the model through it, as its client does. Every passed request is logged beside
the gateway's log as its answer starts; refusals too, until the log reaches its cap.

Nothing watches the declaration: a turned switch is read at the project's next lookup of
its execution, which then ends the project's running container — until then a session already out
stays out. A declaration that does not read shuts the way out.

The SQLite database and the agent registry are plain local files with no encryption. They record
every signal, including whatever text your specs, results and verdicts carry.

**The UI page loads nothing from outside.** Its graph libraries (cytoscape, dagre, cytoscape-dagre) and its type
faces are served by the server itself from `gfso/web/js/vendor/` (licenses in `js/vendor/LICENSES.md`); each script keeps its
subresource-integrity hash, so a file changed in the installation does not run in a tab that can drive the local tool
surface, and the page's policy allows scripts, styles and fonts from its own origin only. The engine, the API, every verb
and the page all work with no network at all.

## Supported versions

| Version | Supported |
|---|---|
| the newest `0.x` release on PyPI | yes — fixes land here |
| anything earlier | no |

One version is supported at a time, and it is the latest. A fix arrives as a new release rather than
as a backport: a `0.x` line with a single maintainer cannot honestly promise to carry two.
`gfso --version` says which one you are running, and `gfso doctor` prints the rest of what a report
needs.

## Reporting a vulnerability

Use GitHub's private reporting — **Security → Report a vulnerability** on the repository. Please do
not open a public issue for a security defect. If private reporting is not available to you, write
to kashokhin@gmail.com instead.

This is a preliminary research release: expect an acknowledgement, not a schedule. If you need a
guarantee, fork the commit you audited.
