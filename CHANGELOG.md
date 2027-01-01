# Changelog

Notable changes to the reference implementation. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions follow
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

The **canon** (`docs/applied_gfso_v4_en.md`) is versioned separately from this package and carries
its own Changelog section; where a release re-anchors the code to a canon version, that is stated
below. Nothing in this file states a measured effect of using GFSO on real work: what the experiment
that would establish one (E3) has shown so far, and what not, is in `docs/RESULTS.md` and
`docs/EVIDENCE_LOG.md` §13, with §3/§9/§11 for the earlier ones.

## [Unreleased]

### Removed
- One door per effect. The verb `next_step` → `next_steps` (its first step); `get_dependencies` →
  `get_graph(deps=true)`, which answers the Dep edges alone with their direction in words, glue and provisional
  standing — over `/api/run` both old names are refused naming the new door. HTTP `GET /api/holes` and
  `GET /api/tasks/{id}/solver` → `list_holes`; `GET /api/tasks/{id}/projection` → `project`;
  `GET /api/tasks/{id}/verdicts` → `POST /api/verdicts` (each node's verdict with its `history`); `GET /api/graph` now
  answers only the page's read (no frontier) — the verb's whole answer is `POST /api/run/get_graph`.

### Changed
- In a project whose live nodes people hold and issue, the trouble of one node a named executor performs is that node's:
  an account's limit, a refused credential or its place down leaves it waiting for its next try (`waits_for_retry` on
  `get_task` and its step: the cause, since when, until when, its issuer's moves), a repeated fault of the system's parks
  it with its report, and a stream not read at its end leaves its move to its issuer. The first live node a role holds or
  issues brings the project's stop back; a stream found forged stops it always. An ACCEPT naming an executor whose place
  is down is refused naming `perform="chat"`, nothing written.
- Where a node's issuer chose the validator (`set_checker`), each delivery of that node is validated with no further
  call, under a mode or none, by the registered validator or, with none registered, a fresh one over the commit its
  DELIVER records; the choice starts it at no other node. With no mode the choice is now taken, and the PASS waits for it.
- An internal node self-verifies (§10.3), no validator imposed: where its own holder signs its PASS with no external
  check on the current delivery, the first call writes nothing and returns a reminder with `confirm_needed` — "no
  external check was made of <id> — sign anyway?" —; repeated with `confirm=true` it signs as before, or
  `validate_result('<id>')` checks it first. No refusal, nothing logged on the reminder; a seam the person issues keeps
  its obligatory check.
- The person's name `user` is signed from his page or from an MCP connection logged in as him: taking a name is a
  connection's log-in, `act_as('user')` his own — locally with no token, under `--protected` with the one `gfso agent
  user` prints. `act_as('')` logs a connection out and `act_as('<name>')` re-logs it in under another name; one live
  connection holds a name, his own as any other. An MCP connection that has taken no name, and a local client with no
  credential (a script, curl, `gfso run` with a server up or not), read and sign nothing — a filter against an agent's
  casual call, not a barrier; its move is refused naming the page, `act_as('user')` and `gfso agent <name>`. It still sends the server's own life (a lease's beat, a stop, a wait), and its witness of work
  past the system is recorded with no actor (`unsigned`), never as the person.
- In a project with no mode, every seam the person issues to another name keeps his word, with no scope set: an issuer
  move there from an agent's connection carries his words (`user_said`), from his page none; a call no door served keeps
  the earlier rule.
- A seam's holder working in its chat holds it solo by its own act: a move under its name over MCP (taken by `act_as`, or launched with its token) records that it performs in a
  chat, and each seam the person issues to it is a top as the mode scope made it. `set_mode(node=…)` is refused with
  that reason, the page's switch is gone, and a scope stored earlier reads its holders as working in a chat.
- Every seam the person issues — any node whose version he signed for another name, at any depth and under any mode,
  his whatever mode is set after it — is checked by the project's validator against every criterion, and `set_checker(…, "self")` is refused there. The check comes before the result reaches him: the holder's
  DELIVER of a tree is refused while no check of it stands or a FAIL does, naming the failed criteria. Any FAIL of that
  tree under the current criteria, his or the validator's, stands whatever comes after, so a FAIL sends the holder to
  rework; else the validator's last PASS of the current round stands. A check names the tree its run read when it began,
  and a run of an earlier round is not recorded there. `validate_result` on the node at work checks the holder's
  committed tree, moving no state, and no DELIVER lands while it runs; a refused report counts against the tree it was
  made on. His own FAIL's criteria and words reach the rework and the validator's next check, and the holder's step
  names the check before the DELIVER. Once delivered, his PASS stands on that check, and a record by his own hand does
  not stand in for it. The system makes none of his moves. A delivery that records no tree is observed only by a check
  of its own round naming none, and registering the validator where it records none says so. With no validator
  registered, the issue, the delivery and the
  refused PASS name its registration.
- A validation is the system's run of the pinned checks on one build of the delivery and one validator call that
  decides each written criterion from what was observed; the verdict is the AND of the criteria, computed by the
  engine. The validator searches nothing past the criteria. What a FAIL observed goes to the executor with the FAIL and
  binds nothing past that delivery; what must keep holding is a criterion its issuer pins by a revision (§12.10).
- A DELIVER handing in the very tree a FAIL stands on, under the criteria and split that stand, is refused at every
  door, naming the FAIL's criteria: no second validation is bought for the same files. Its executor changes the work or
  CHALLENGEs the criterion; a revision, or a re-cut of the split, lifts it. A FAIL that decided no criterion — the
  validation's copy or build of the tree failed — does not stand on it: the same tree is validated again. One validator
  kind remains, `llm-validator`.
- A validation that returns no verdict follows one rule: not started, it waits and is given back; started with no
  value, it is asked once more; a second no-value is recorded ⊥. A door refusal no wait lifts (no working directory, no
  DELIVER on record, no copy possible) is recorded ⊥ at once with its cause.
- The person's words reach the validator only as the root's written criteria; the Level-2 goal reading reads them
  before the go, and new words of his re-gate it. A revision keeps a criterion's `asked` unless it says other words.

### Removed
- The validator's second model (contact reading: `set_mode(contact=)`, `GFSO_CONTACT`), its outside finds, the seams
  advisory and the hand-over of a held seam (`get_verdict`'s `outside`, the issuer's `outside` question).
- Validation batches and citations (`GFSO_VALIDATION_BATCH`), the retry model (`GFSO_VALIDATOR_RETRY_MODEL`) and the
  other re-validation routes.
- The criterion the go added, «answers the person's words» (`intent_check`, the report's `quote` field).
- The cross-delivery ledger of standing findings and the rulings on it: the verbs `return_finding` and
  `rule_unrun_finding`, `retire_findings` on ACCEPT_CHALLENGE, `get_task`'s `regression_probes`, `get_verdict`'s
  `findings_not_reproduced` and `retired_after_refutation`, the closure's `orphaned_refutations`.
- The roster kind `unittest-checker` and `register_agent`'s `oracle_map`: `register_agent` refuses the kind, and an
  entry of it already on a roster is kept in the file and read as nothing — no node is validated by it.

### Added
- A mode holds on the work the person issues below a node he holds (§10.4: autonomy is per task and role, not a global
  mode): `set_mode("solo", perform="in_chat", node=Y)`, Y's Del a name of his (`user`), set or dropped (`mode=None` with
  the node) only from his signed-in page, in a project with no mode — one scope record per project, and a project mode
  is refused while it stands. Every node he issues below Y to another is a mode top X, held by its Del as a person's solo
  agent holds his own project; Y itself, his own work, lies under no mode, and a direction he issues later is a top from
  its ASSIGN. Setting the scope changes no packet. Inside a top, every node issued goes to its holder (a third party is
  refused as a seam inside solo) and self-verifies below the seam, who checks it being the holder's own choice, no words
  of the person's. At X the person's word stands, as at the root of his own solo project (§10.1, §10.2): every issuer
  move there — its packet, its verdict, its re-issue — carries his words or comes from his page; X's
  Level-2 goal reading reads X's packet and his words over Y and above it. X is observed by the scope's validator. A go anywhere in a top is the holder's own split — no words,
  nothing heard as the person's — and at X maps onto the contract as issued, its checks included: `plan(request,
  root_id=X)` hands a file whose root criteria are X's contract, a file off it is refused at the plan and at the go, and
  the go says it maps onto that contract, never that the file's checks were fixed. Below X, `plan(request, root_id=)`
  hands the holder the file to fill; no branch of the shared checkout is switched, nor named to commit on. Outside the
  tops every reading is as with no scope — who observes a node, what `validate_result` takes, which observation binds —
  and only what the system would do by itself with the scope's validator is cut: no delivery there is validated, bound
  or said to be by itself, and a restart stops nothing on its account. The graph read serves `scopes` and each node's
  `scope` and `mode_top`. His revisions of Y — from his page, or with his words — are heard on Y, so each top's
  Level-2 goal reading reads them; a re-ASSIGN that makes a node of his a top makes his words its goal as his first
  ASSIGN does; a top is never issued or re-issued to a registered machine, which executes by dispatch where
  the mode performs in a chat; and with a scope, a node on a name of the person's is his at a server start, whatever
  executors the project has, so the project runs on.
- A console already running takes a stream's name without a relaunch: `act_as(name)` over its own gfso connection, for
  a name the person opened (a node he assigned to it, a root he made for it) or issued. The connection — its bridge's
  lease, now sent with every call (`X-GFSO-Lease`) — signs as that name alone until it ends, logs out (`act_as('')`)
  or logs in under another (`act_as('<other>')`): `/clear` and a server restart keep it. Leaving a name is voluntary,
  as taking it is, and never refused: where it still owes moves of its own in any project, the first call leaves
  nothing and returns a reminder naming each as it is (ACCEPT, DELIVER …) with `confirm_needed`; repeated with
  `confirm=true` it leaves, the reply naming them — the next holder of the name picks them up — and the project's feed
  recording that the name was left by its connection with those moves owed. A project that cannot be read is named as
  such; a holding another connection took says nothing of the moves, now the new holder's. One live connection holds a
  name (§2.6): a second is refused, naming since when it is held; a connection recorded under its console — a bridge
  or a stdio server — is alive while its process is, one unrecorded by the server's lease list, and past a lapsed
  holder the name passes and the old connection signs as no one; a stdio server frees its name as it ends. The taking is kept in the sign-in state with person, connection digest, credential and
  time, and every move after it records `via=as:<digest>` (Thm 11). Locally by default the claim suffices (the
  connection's OS owner is the person); under `--protected` it takes the name's own token; past loopback it is refused
  for the launch token. `act_as()` with no name says who the connection signs as. The lifts that said "launch with
  GFSO_TOKEN" name it first.
- Work past the system is measured from records, never refused (§16.9 #11, Cor. to Thm 11): `metrics` serves
  `past_the_system` per repository a project works in — the commits made there by hand during the project (git's
  reflogs of every worktree's HEAD and the person's branches; a pull, a checkout or a merge is no such commit) while no
  node attached there was taken, whose content (patch, or every path's result) neither the system's recorded work, nor
  what was made while a node was taken, nor a commit from before the project carries. A commit made while a node is
  taken there is listed apart (`in_work`), whoever holds it, a direction taken for months included. A chat's ACCEPT now
  records the repository and HEAD it was taken in; a node taken before that record is attached to the repositories its
  project works in, where its holder performs in the chat. The reading is kept in the project's record, as a reflog
  expires. Everything the reading needs is kept as it is seen — how each commit was made or brought, the content of
  every commit that carries work, each chat delivery's range at its DELIVER, the repository a reading was taken in —,
  so a worktree removed, a branch deleted, an expired reflog or `gc` changes no reading already taken. A commit no
  record says was made here nor brought (a pull, a fetch or a clone a reflog records — never where it sits: a push
  puts the person's own work on `origin/*`) is said apart as `undecided`, never counted. A chat's ACCEPT and DELIVER record the repository by its main worktree; a file set back to what an
  older commit left is a change, not a copy of it; a commit in the second its node was delivered is that node's.
- `gfso witness <project> --install`: a Claude Code hook the person installs in one repository — written into its
  `.claude/settings.local.json`, kept out of git, and recorded in `data/witness.json` as that project working there;
  `--remove` takes it out. After each tool call it compares git's status of the working tree; a change while the
  console's principal holds no node taken there is recorded once in the project (`witnessed` in `metrics`, through
  `POST /api/witness`) and the agent is told to take the node or stop. It never blocks: it exits 0 whatever happens,
  takes no index lock, and is silent on a settled project. Each recorded write is a `witnessed` line on the project's
  live feed, so an open page re-reads the count at once; the count is every write ever recorded, the last hundred kept.
- `gfso hold <project> --install`: a Claude Code Stop hook the person installs in one place, written into its
  `.claude/settings.local.json` and kept out of git; `--remove` takes it out. While the frontier gives the console's
  signer — the name its connection took, or the person's own `user` — a move of its own, every stop is turned back
  naming those moves in at most 800 characters, ranked off the log: the task it is on — the node of its latest move —
  with its directive verbatim (the frontier's most urgent where it has made none), each node a FAIL sent back in a
  line, the rest named in one. Stopping is no move; the way
  out is one (DELIVER, CHALLENGE, BLOCK …), which takes the step off. A move of the person's, an optional or another
  party's, a stopped run, a settled root, a subagent's stop, a driven CLI, a connection whose taken name was refused or
  a console with no gfso connection hold nothing; with no server, or no such project, it says which and lets the
  console stop. At or above 75% fill of the window (`--ceiling <pct>`, 0 off) a stop goes through, recording nothing,
  so a session can close; the window is the statusline's own measure when present and fresh, else `--window <tokens>`,
  else `CLAUDE_CTX_WINDOW` — with none the ceiling is inert, and install says so. A step is the person's (`persons`)
  only where the door asks his words for it, one rule for both (`tools.persons_move`); the observation of a
  delivery is the system's step, so once delivered the holder owes nothing and is let stop. One live connection holds `user` as any name: of two of his consoles, the one logged in as him is held, the other reads. A step whose work a holder's hands perform (`PERFORMED BY`) is optional on the
  frontier: it holds no stop and wakes no `gfso wait`; the offer before it stays the holder's move. It reads `GET /api/steps`: the frontier as the call's signer and the run's state, marking nothing. The frontier
  marks each move that is the person's — an issuer move on a node he issued — `persons`.

- Where the person sets the goal — a root, a mode scope's top, a seam he issues — its Level-2 goal reading reads his
  own recorded words, the goal as given, the request as he asked it and his words at the go and on revisions, not the
  plan's goal alone; a criterion whose pinned check is in words decides the obligation its `asked` quotes. The
  validator reads the written criteria alone: its packet carries no words of the person's, and the system adds no
  criterion of its own at the go.
- `set_checker(task_id, checker, user_said)`: who checks a part below the root's seam is its issuer's choice — `self`,
  its holder, or `validator`, observing its every delivery, its PASS standing on that record — on the person's words;
  the signature is the issuer's either way (§10.2). Where the instrument is owed — a seam, or the top of a scope no
  one session carries — a staffed validator always checks; the choice is made under a mode. Each node serves `checker`,
  who checks it now: `validator`, `self`, or `independent` at a seam no validator observes (a verdict not its executor's).
- `set_mode(..., workdir=)` registers the project's validator where it has none, and on the agent door `project=`
  enters that project: a small solo in_chat task takes the canon's acts — set_mode, the plan asked and handed in, the
  go, DELIVER, `gfso wait`, the person's PASS — and no call beside them.
- A tech report says from whom, to whom and about what: each carries an `id`, its `actor` (who signed it), its `node`
  and its `addressee` — the node's issuer, whose moves can give the reporter its move back, or the person where that
  issuer is a machine (no packet reads a report back) or no node is named. `resolve_report(report_id, how)` resolves
  one, by its addressee or its author only, a refusal writing nothing; a resolved report stays in the log with
  `resolved_at`, `resolved_by` and `how`, and leaves every open count: `tech_reports` lists the open ones, `count`
  being theirs and `resolved_count` the others', and `resolved=true` lists every one. Reports stored before take their
  place in the log as their id and an addressee by the same rule, open until resolved.

### Changed
- With no mode set the person's agent is the person: the system answers none of his disputes, resolves none of his
  blocks and signs none of his verdicts — a registered validator observes his deliveries and records, and he signs
  (§10.1: Del names the role's holder). It moves only where a machine holds a role, and a graph only people hold runs
  on after a restart.
- No re-issue out of ESCALATED is counted, the AUTO root included (§12.15 Φ3): every re-issue is a new version that
  ends by its deadline and the bounds, its spend bounded by the account's limit.
- A dependency is declared or removed only by its consumer's issuer — the holder of its parent's split (§11.5) — at
  every door, every refusal read before anything is written; a revision's edges are written once its ASSIGN took.
- Under solo and semi in_chat a part the person's agent holds self-verifies below the root's seam (§10.3): the
  validator observes the root, running the parts' pinned checks, and a part only where its issuer chose the validator;
  `validate_result` checks one whenever the agent asks.
- DELIVER starts the validation of an observed node by itself and says how its end is waited; the step that asks the
  person to sign carries each criterion's reading, each on one line under a bound that names where it is whole;
  `gfso wait` prints that step whole.
- A wait a person owns runs on a person's clock: where the party a waiting state waits on is the user-agent outside
  AUTO (SOLO, the part of SEMI it holds, its issuer moves over the children it issues, and a graph with no mode, where it
  is the person) or a person no registered role stands for, a project that sets no bounds of its own waits OFFERED,
  CHALLENGED and BLOCKED 180 days, VALIDATING 14, ESCALATED 30 and CANCELLING 7, and writes a default deadline 180 days
  ahead for any node with a wait on such a party. The waits the system's own sessions own (AUTO, the nodes of SEMI's
  lower part between two of its executors, and under `perform="dispatch"` the session's cancel handshake) keep the
  server's. An executor session's process is cut at what is left of its deadline and never later than the server's
  own bound (`GFSO_DEFAULT_DEADLINE_S`), so a session dispatched under a person's deadline is still cut on the
  server's scale. A node handed to another performer gets its supplied deadline chosen anew. A deadline already written is never rewritten:
  `set_mode` names the live nodes left on a supplied deadline under half the new default (`short_deadlines`) and says
  their issuer extends them by `revise`. Before, a person away one night had their node's deadline lapse, and two days
  later the node and its subtree were abandoned. A project's own `bounds` and `deadline_s` win over all of it.
- Moves and the next steps stay fast on a large graph: a signal is answered in 0.6 s on a
  2,000-node graph where it took 10 s, `next_steps` in 0.5 s where it took 21 s, `get_graph` and `list_holes` likewise —
  a question about the whole graph is read once per change to it, no longer again at every node it walks.
- What is in work is read from the log alone: a node taken (EXECUTING, REWORKING) is in work whoever holds it and however
  they are connected. The server no longer keeps who is connected: the presence of 0.4.0 (a node a live party works over
  the MCP door seen worked while connected) is removed, `working` in `/api/runtime` is an empty list, and the page's live
  feed sends no `working` event.
- The next step names the work in its holder's hands before any standing offer: a re-offered node is re-accepted first
  only while consented work goes on beneath it, otherwise it is an offer taken when its work starts.
- A server's start stops a project only where the system starts sessions of its own (SEMI, AUTO, a dispatched SOLO, or a
  node the system holds — the roster now read before that question, so a node a registered executor holds is stopped
  too): a SOLO performed in the chat runs on after a restart, a delivery it left waiting validated as it was asked.
- Running the system's executors on this machine, outside Docker, is the person's word given on their page (the projects
  list; `POST /api/local_agents`, a page session alone) and kept in `data/host_execution.json`. `GFSO_LOCAL_AGENTS` in the
  environment or `data/serve.json` no longer gives it: both are the agent's to write. Like the mode, it holds against
  an agent using gfso's own tools; a process of the person's that acts as their page is the person here
  (SECURITY.md). An installation that relied on
  it allows it again on the page; until then such a project stops, saying so.
- Under `solo` with `perform="in_chat"` the plan is the person's own agent's, written with the person (§4.5, §11.5):
  `plan(request)` calls no model and hands back the plan file to fill — the goal in the person's words, a criterion
  with its check per thing they asked; the go on it calls none either. The system still fixes those checks in the graph
  before any work, runs them once over the base where a container holds the project — naming each that cannot run, or
  already holds there and so decides nothing about the work; on this host bash only reads each, running none, and it
  says none ran — never a gate, and a validator other than the agent signs the root against them.
  `plan(request, model=...)` still has the system write it; `auto` keeps the system's planner. Measured on a fresh client: the system's plan took 10 of 18 minutes where the bare
  agent took half of one, and grew 3 asked requirements into 9 criteria.
- Under `solo` and `semi` a new root's go, by any route (a plan file, a spec, a request), carries the person's own words
  agreeing to the plan they were shown (`user_said`), and a root's criteria change after it only with such words
  (`edit_criteria`, `revise`, `edit_scope`, any re-ASSIGN of its packet); without them it is refused, nothing changed.
  The words go on the project's feed for the person to see; nothing checks they are the person's. A request in a solo
  chat is answered, as `plan` is, with the file to fill and no model called.
- Work done in the person's own chat goes on the branch the system names, `gfso/<project>/work`, in their own working
  tree: the go and an ACCEPT say so wherever it stands on another branch, asking the agent to switch that checkout, tell
  the person, and switch it back once delivered. README, SECURITY.md and USING_GFSO.md say what holds there: the agent's
  commits are its own, and nothing of the system's keeps them off the person's branches.
- The go on a plan file whose review the system ran turns the Level-2 gate off under that plan alone, never for the
  project's other goals. A plan counts as reviewed only by the system's own record of its review of that very text,
  never by a `[review]` line in the file; any other file is gated as any split.

### Fixed
- A name a console took (`act_as`) is the console's, not one bridge's: the holding is kept under the console (its
  process by pid and start time), so every live gfso connection of it signs as the name — a new bridge Claude Code
  gives it on `/mcp` or after a crash, where before the name stayed on the gone bridge's lease and the Stop hook said
  «seam not held: this console signs as no one», and either of two live bridges alike. A conversation resumed in a
  new Claude Code (`claude --resume`) is the same party: its console carries the name with no new `act_as`, where its
  conversation is one the name was taken in, or joined by a `/clear` its Stop hook saw, the old console's process is
  gone and no live console holds the name; the carrying is recorded once in the sign-in state with the conversation and both
  consoles, and `act_as()` names it. Another
  conversation, a live old console, or a name taken since signs as no one, as before.
  A bridge's lease stays the credential, a console's only while its bridge is alive and recorded under it; the taking
  is recorded once with the connection that took it, whose digest its moves carry (`as:`); one live console holds a
  name. A sign-in state from before opens under its write lock, each holding read under the console its connection's
  record names, else under its own connection — one way: an older build cannot take a name on a migrated state; a stdio server's end no longer logs its console out, and one recorded
  under no console, its own console, lets its name go as it ends.
- A call signed by no one that names a project nobody made is refused for its signature, with the ways to sign, where a
  verb that may make a project (`register_agent`, `create_task`, …) answered that there is no such project.
- A copy validated on this host gets its interpreter from the one the installation declares (`GFSO_JUDGE_PYTHON` in
  `data/serve.json`, or exported), no longer from the `python` on the PATH of whichever console raised the shared
  server: raised from a console on another conda env, every validator ran that env's python and a delivery green on its own
  run got «No module named pytest». `gfso setup` declares the python its console finds where none is declared, and
  says so. `gfso doctor` names it and blocks where none is declared (naming `gfso setup`), where the declared one is
  not there, where a copy lent from it as a validated copy is makes no environment, and where the declared interpreter's
  site directories are not on that copy's `sys.path` as a validated command starts it. Declared none, the raising
  console's python stays the fallback, logged as unchosen; a declared one that is not there, makes no environment or
  does not say its site directories, refuses the copy, a cause not the delivery's, never replaced. The copy sees the
  declared interpreter's whole environment: its site directories — purelib, platlib and its user site where it reads
  one, asked of it — are processed in the copy as site directories (`site.addsitedir`, their own `.pth` files run:
  editable installs, pywin32, namespace packages), while the copy's own user site stays off and its `pip install
  --user` refused. After the copy's own `bin`, PATH holds the declared interpreter's scripts directory — on posix only
  where it is a venv's or a conda env's —, and on Windows a `python3` shim stands beside the pip shims.
- A pinned check run on an interpreter the installation never declared, whose own `-m` line says it has no module the
  command runs (`python -m pytest` → «No module named pytest»), decided nothing of the delivery, exact or not: its
  criterion is undecided (⊥), the reason saying how to declare one, instead of the output handed to the validator to
  FAIL on — a FAIL that then refused the same tree's re-delivery; a validator's FAIL whose evidence names that same
  missing module does not stand over the ⊥. The tree is validated again: the one re-ask, then past the recorded ⊥ the
  issuer's re-ASSIGN keeping the contract and the executor's re-delivery of it. On the declared interpreter, or in a
  container, the same line is decided as observed.
- Under `solo` and `semi` every issuer move on the root is the person's (§10.1, §10.2, §11.2): ACCEPT_CHALLENGE,
  REJECT_CHALLENGE, RESOLVE_BLOCK, CANCEL and the re-issue of an ESCALATED root (`revise`, `reassign`), as PASS and
  FAIL already were. From an agent's connection each carries their words (`user_said`), heard on the feed and kept
  with the goal's words; refused otherwise, nothing written; from their page it needs none. The step offering such a
  move says it is the person's to answer: their agent, told "This is YOURS", answered the question its own CHALLENGE
  had put to them, in their name.
- `next_step` and `next_steps` asked under a node walk only its subtree: on a graph carrying several streams the walk
  covered every node, and the holder of one was handed another's verdict to sign.
- The reply to a signal names the signer's own next step first; another party's is named only when none is theirs.
- A client's instructions say the machine is set up where the server holds a model credential and a declared
  execution, and the go of a plan the person's chat performs names its next move as every move's reply does: a fresh
  client ran `gfso doctor` again after its restart and asked `next_step` before its DELIVER.
- A graph people hold with no mode, a live node on the standing agent's name and no executor or validator of its own
  runs on at a server's start: it read «Stopped» after every restart though nothing of the system's runs there. With a
  validator of its own registered, or a live node it issues to another — whose dispute the system answers for it — it
  stays stopped until its Start, the instruments now known before that decision.
- Under `solo` and `semi` every text a client reads where a root's sign-off is owed — the DELIVER's
  `awaiting_verdict`, `next_steps` and `gfso wait`, `get_verdict`'s `say`, the feed — says the verdict is the person's:
  show them the validator's verdict on each criterion with what it observed, ask, and sign with their words or let
  them sign on their page. Only the feed said so, and a client signed the root itself and was stopped as self-approval.
- A chat's DELIVER of the very commit its work started from is refused, no validator started (it handed the base to a
  paid validation, which FAILed): where the work's branch moved past it, naming where the work is to check out and
  deliver; else, with files uncommitted, saying to commit them on the work's branch if they are the work, or to
  deliver with `nothing_to_commit=true` if none of it is in them — never to commit the person's own files. Under
  `solo` and `semi` a root's PASS or FAIL is the person's: signed from their own page it is their word; from an agent
  it carries their words after the validator's verdict was shown, recorded on the feed. The go's own say reaches the client under a plan file's go (the door's head had
  replaced it), and the root's PASS says to switch the person's checkout back from `gfso/<project>/work`. The person
  runs the sign-in themselves (`! gfso credential claude --sign-in` in a chat), as doctor and the protocol now say. A
  stale queued run names what moved — its state or its generation.
- In a solo chat the page shows the agreed checks before the go: `GET /api/plan`'s `root_criteria` are each
  `{name, description, check: [{behaviour, command, expect, exact}]}`. A plan with parts that the person read and gave
  the go on is reviewed by that reading: no review by the system's model, unannounced, holds its parts, and the go
  says to take each part and deliver the root once they pass. Every field of a root's packet under `solo` and `semi`
  (its goal's words, criteria, scope, register, deadline) changes only with the person's words, said on the feed. A
  chat's DELIVER of a commit off `gfso/<project>/work` says so, naming where the work branch stands.
- A verb that makes a project and is refused there (`create_task` on a name never opened) answers its refusal to a chat client, not "Cannot operate on a closed database": the reply read the news off the engine the refusal had just unmade.
- A missing or refused credential stops the project once and says so once (one booked authoring wrote five STOPPED
  lines), the plan's authoring ends at the first refused call instead of folding and repairing over empty answers, and
  the stop lifts as soon as a credential is set, saying so, not "the account's limit lifted" — it held ten minutes past
  the credential that lifted it.
- `gfso doctor` no longer tells a person their own chat's work needs no credential: the system's own calls — a plan's
  author, every validator — need one in every mode.
- A plan no longer passes off the system's own requirements as the person's. Each criterion names the words of the
  request (or of a note) that it states (`asked`), and the system checks them against the request word for word, with
  no model. The graph keeps each criterion's `asked`, and only the criteria a round writes are read; a criterion it
  leaves as it was is not read again. When the system writes a plan from the request (with the customer's notes, which
  count as asking too), any criterion whose words are not there goes to the plan's repair. Whatever survives the repair is listed in the plan file (`review.beyond_the_request`) and in the
  plan's answer as the system's own, for the person to keep or strike with a note; the plan is never refused for
  it. A three-criterion task used to come back with nine criteria, and a stranger's run once spent 57 minutes on
  escaping rules nobody had asked for. A plan a solo chat filled with the person is theirs: never repaired for it,
  nothing of it said to be the system's.
- On a project whose work runs on this machine, a plan's check that bash refuses as written (an unquoted `(`, an
  unclosed quote) is found before the go and sent to the plan's repair, as on a container project: bash reads each
  check (`bash -n`) and runs nothing of it. Such checks used to reach the go unrepaired, with the plan saying only
  that its checks had not been run; it still says they have not been run, only read. A plan a solo chat filled
  and handed in is read so too.
- A customer's notes on a plan are read, beside its goal, for the demands they make on the delivered result, a later
  note standing over an earlier one it contradicts; a note's directive about the plan's own text (keep this check,
  change only that input, how a declaration is written) is answered by the plan's change and becomes no duty no check
  of the work could decide — such notes came back NOT ANSWERED on every round.
- A delivery whose `build` is only quotes (`""`, a client's way of saying none) builds nothing; it was run as a
  command, exited 127, and failed every criterion.
- Deleting a project removes its places on this machine under every base; a file a process still holds keeps only its
  own directory, and the deletion completes.
- The instructions name this machine where the person chose it (`in_chat`, an executor with no container).
- A report holding a backslash-u with no four hex digits after it (a Windows path's user directory) is read, the
  sequence as written; a report still unread after that repair is located where the model wrote the error.
- A FAIL its build made, or a copy that is not the delivery, names no validator model and no tools: no model ran.
- Inputs laid for a hand validation (`probe_inputs`) are kept under their project and go with its deletion.
- Deleting a project removes its own branches and refs in the person's repositories (`gfso/<project>/*`,
  `refs/gfso/<project>/*`), keeping `gfso/<project>/accepted` and any branch checked out in a worktree: a project made
  again under the name started its nodes from the old attempt's code.
- A landing never overwrites a result it does not contain: where `gfso/<project>/accepted` holds a commit the new
  result does not have in its history (an earlier root's result never merged, or a deleted project's under a re-made
  one's name), the old one is first kept as `gfso/<project>/accepted-<UTC time>`, which deleting the project keeps
  and the next import into the project leaves out. Every landing, a chat-performed root's included, moves it so.

## [0.4.0] — 2026-11-17

### Changed
- A verdict reads the delivered work: the system runs every pinned check itself on a fresh copy of the delivery before
  the validator (one that is not exact is matched as a part of what it prints), and a pass the delivery does not
  reproduce decides nothing; a pin that ran past its time, or a program the delivery should hold and lacks, is read as
  for an exact one. Where the validator changed a delivered file in its own copy, a pass the system's own run does not
  decide is no verdict (the instrument's defect, never a FAIL of the executor). A third validation asked at a door after
  two that decided nothing on the same delivery is refused, naming what lifts it.
- Before the go, the planner runs every pin of its plan once over the base, in the container where the checks run. A pin
  bash itself refuses (its run and `bash -n` both), or whose own input file the place cannot lay by its name, goes back
  to the plan's repair with their own words; a program bash finds missing is listed for the reader, never flagged. The
  plan file says what ran (`review.pins_on_the_base`; on a host execution, that none ran), and the plan's answer keeps
  such a pin open. Never a gate.
- The plan reaches the person's page when it is written (`GET /api/plan`, the `plan_written` event), and under AUTO the
  page opens then, once per project while the server runs. The go says, in every mode, when the work runs on this machine outside Docker,
  which of the person's files the agents' copy lacks, and the goal as given; the page's header shows the same.
- Once a project has work, who holds it changes only from the person's page (its mode popover): an agent's connection,
  the CLI and a named token are refused, naming that. A second `refine_plan` over a file whose note was answered is
  refused, naming the go.
- A dispute that names a pinned check — by its id or by quoting its behaviour whole — questions that check's criterion,
  so the issuer's honest re-pin lands; an acceptance carrying a re-pin the contract does not take is refused whole,
  naming the re-pin that lifts it. An executor report that does not parse records the parser's own reason; an escape
  JSON does not have (a model quoting `\xNN` in prose) is read as the two characters it wrote.
- Everything gfso starts goes through one door (`gfso.adapters.children`): no console flashes, and with
  `GFSO_NO_WINDOWS=1` nothing is put on the screen — the sign-in is not started and the person is told the steps
  instead. Every on/off switch reads one way (`1/true/yes/on`, `0/false/no/off`; another word is refused naming the
  variable), bar `GFSO_NETWORK_RECORD`, which takes only `off`. `GFSO_DATA_DIR` is honoured everywhere; state files are written atomically, keeping their mode.
- The graph is open to read from wherever the server is reachable (a phone through `tailscale serve`, the LAN, another account on the computer) and moves only with a name; `--protected` closes reading too; a container's call through Docker's port forwarder is served nothing without a token.
- The person is written `user`; databases from 0.3.0 are migrated once (at the server's start, or `gfso migrate`); `agent` and `user` are reserved.
- An issuer's answer to a dispute that the system refuses before its signal is logged as a refused move with its reason, so the issuer's next turn reads it instead of repeating it; a reading the issuer adopts is written into the criteria, where the validator reads it.
- The go opens the project's page in the person's browser on a server on their own machine (`GFSO_OPEN_PAGE=0` keeps it closed): told in words to write the link, a fresh client said it only at the end.
- A move is signed by a name its credential carries, resolved by the server in one place for every door — the page,
  `/api/run`, MCP over HTTP and stdio, the CLI with or without a server, `gfso wait`, a session's lease — and never typed
  by the caller: a signer argument naming a name the credential may not sign as is refused, naming what lifts it. On a
  server bound to loopback the person is whoever the operating system says owns the other end of the connection: his
  page moves with no sign-in step and no cookie, signing as `user`, and so does any client of his with no credential;
  another account on the computer reads but moves nothing, and a connection Docker Desktop's port forwarder holds for a
  container is served only the page's empty shell; only the server's own port, at the address it holds, is the page's origin (`localhost` and `::1` also name an address another account may bind). `gfso up --protected` asks a sign-in as well
  (`gfso ui` opens it; `--host <name>` prints the link for another device, as a phone through `tailscale serve`); a
  session counts only at the name it was opened at, a loopback one only from the person's own connection and never
  through a front. A console of its own name signs through a token `gfso agent <name>` issues (`GFSO_TOKEN`). A front's
  name, a bind past loopback or a forwarding header with no credential moves nothing. `GET /api/whoami` says who a call
  is; the log keeps the credential (`via`) beside the signer. `GFSO_AGENT_ID` names nothing now: a console launched with it and no token is told what to
  run.
- One door for every user-agent, the client's kind read at it — a coding agent that waits in the background (`code`) or
  a chat that hands the turn back to its person (`chat`): its bridge's header, else its client's name, else `chat` —
  and each kind served its own instructions at initialize. No verb holds a call to wait: `next_steps` answers at once,
  the long wait is one server endpoint (`POST /api/wait`, which `gfso wait` runs in the background), `plan` and
  `refine_plan` start their writing and answer with a handle, and a chat learns what its run needs on its next reply.
  A project waits on one plan, its latest asked, kept on disk until it is read: a person back after hours or a restart
  finds it and pays for it once, a failed writing ends the wait and says why, and with no server the plan is written
  in the call.
- `gfso setup` removes the agent images an earlier version built once no declared execution names them, and bounds
  Docker's build cache, saying only what that freed. A new page, `docs/DECISIONS.md`, says why the product is built
  the way a user meets it, each decision on the canon clause it rests on or named the product's own choice.
- With an executor on this host (no execution declared, the person's own `GFSO_LOCAL_AGENTS` word) the system writes no
  branch, index nor working tree of the person's either: every passed node's delivered commit — a system place's, or
  one a person or a chat delivered in their own tree — joins its whole's place, the root's accepted commit lands as
  `gfso/<project>/accepted`, a whole the person holds is named each part's commit to merge, read from the record and
  git after any restart, and a place made again after the clearing starts from its node's own last delivery. Running
  dispatched work on this host is said to be the person's choice, never an agent's. The test suite keeps the Claude
  CLI's state of its own, never the person's `~/.claude`.
- A node's place and its validations' rounds are kept in gfso's own state (`<data>/places/…`), never beside the user's
  repository, where `.gfso-nodes-<repo>` used to grow next to their work; inside a container the paths are as before, a
  place left standing or recorded in the old layout is still read. A server's start holds a project stopped only where
  the system carries its work: a graph people hold is no longer stopped by it, and the stop an earlier start left on
  one comes off when it is opened. The MCP instructions tell the user-agent, before their cut, that it speaks for the
  project, that the rules are derived from the canon with a Lean-checked core, to answer why from `canon` citing the
  section, never to route around a rule, and never to wait inside a call.
- A refused credential, a usage limit or a dead execution place stops a project only where the system's own roles carry
  its work (a mode set, or a live node a machine party holds or issues); on a graph people hold, the asker gets the
  refusal and the people's clocks run on.

### Added
- Every structural move through a door (HTTP, MCP, CLI) is signed — `user`, or `author` for a split the system authors —
  and refused, in the issuer's own words, unless the signer holds the role the move is keyed by: the node's issuer for its
  contract, its Del for its split (Inv-8). Unsigned, the signer is the door's own identity, so no move is logged under a
  holder who did not make it; the MCP door pins the signer to its connection. A goal set for another is issued by its
  signer (§15.2). `available_actions` names each structural move with who signs it.
- Admission reads a pinned probe's command as a POSIX shell reads it — quotes, escapes, comments, here-documents,
  command and process substitutions, subshells and brace groups, pipes, `cd`/`pushd`, the shell's variables exported or
  not, wrappers, `bash -c` and pinned shell scripts with the place they name for themselves — and refuses a program run
  from the probe's own directory that imports the delivery off a path without the working directory: a script, pytest's
  or unittest's collected files, a `-m` module, `-c` code, doctest examples. A path a program adds to its own `sys.path`
  from where it lies (`__file__`) is that directory or above it, never the delivery, and no longer lifts the refusal.
- Admission refuses a probe that hands `python -m unittest` a file outside the directory it starts in: unittest cannot
  import it whatever is delivered, so the probe would fail every run and decide nothing.

- A node a live party works itself over the MCP door — a person's or the user's own console's, held by it in EXECUTING or
  REWORKING — is seen worked while that party is connected: `working` in `/api/runtime` and a `working` event on the
  page's live feed, closed when the node leaves work or the party's last bridge lease is gone.
- `in_chat` works on every project: the user's own agent performs the nodes it holds in their repository, and its
  delivery is the commit it stands on at DELIVER, kept under `refs/gfso/<project>/delivered/<node>`; the judge checks
  that commit out, so what is written after DELIVER is no part of the verdict (it used to be judged as the directory
  went on to be). What is not committed is named and not delivered. Under a container execution the commit is carried
  into the project's volume and judged there; parts a system executor did under a node the agent holds land in the
  user's repository as `gfso/<project>/joined/<node>` (a part a conflict kept out, as its own branch) for the agent to
  merge; a root the agent delivered is accepted as its own commit. A project's executors work in the default container
  under every mode. A repository committed as a bare gitlink is refused at DELIVER; a declared submodule is the user's.
- The first lines an agent reads after the install (`gfso`, `--help`, `gfso run`, `gfso doctor` before setup) say that a
  task asked of gfso runs through its tools after setup and a restart, never written by hand.
- A plan's part may defer its split until named producers deliver (`split_after = {after, why}`): FM-6's remedy,
  "defer the split until contact has made it definable" (§8.6). The deferral is admitted only on Dep producers of the
  part in the same split, at least one not yet settled, with a reason; otherwise it is refused before the build, and
  lifted by naming such a producer or splitting now. So no chain of deferrals grows without validated work between its
  links. Under AUTO the system asks for the split only once those producers are accepted. Its round is handed, as the
  ground the split stands on, each producer's verdict per criterion, its delivery commit and the files it declared,
  read at that commit; the goal's obligations still read the node's contract alone. The run's log says what each
  deferred split was made with. The plan file, the review's projection and `refine_plan`'s list of changes show
  deferrals, and the review names one that waits on nothing its split needs, reported to the customer, gating nothing.
  A plan handed in whole under AUTO cannot defer, since the system never splits it.
- Over MCP each console's connection signs its own moves: a console launched with the token `gfso agent <name>` issues
  (`GFSO_TOKEN`) signs that connection's moves as that name, so several consoles work one graph under their own
  names. A project with a mode (solo, semi, auto) still has
  one user's agent, and a named console is refused there with the reason.
- Before a whole's session, each accepted part joined into its tree is checked for its own added lines: a part whose
  lines are gone or changed in the whole's committed tree is named to the session, with each file and the commit that
  last changed it. A merge that lost a part's work used to surface only at the whole's validation, a round later.
- `server.json` describes the server for the MCP registry (`io.github.Kirill-Shokhin/gfso`).
- One command installs and sets up: `pipx run gfso setup` (or `uvx gfso setup`) installs this release to stay with
  the same tool and runs the installed setup. `gfso` and `gfso --help` open with "Just installed? Run `gfso setup`",
  and `setup` heads the list of commands.
- `gfso wait project=<p>` waits on a run as monitoring: run in the background, it asks only the live server, never
  builds an engine of its own, and exits when the run needs its customer (the root settled, a move of the caller's,
  or the run stopped). The user-agent protocol and the answer to the go use it, so a client is not held by a
  ten-minute call.
- `canon(section)`: the user-agent reads the theory GFSO is built on, by chapter or section, before answering why
  the system works as it does. The text is this version's: the checkout's own file, or the release's on GitHub,
  fetched once.
- The go on a plan file names each criterion its review left open (`open_at_the_go`), and its answer tells the
  person in one line: the root's checks still decide the result, but a failure there points to no part.
- The log names a contract an issuer rewrote under work in hand: "CONTRACT REWRITTEN … N check(s) changed".
- `rule_unrun_finding(task_id, findings, ruling, why)`: where a validator reported it could not run a standing finding
  (`ran: false`), the node's issuer is asked to retire or keep it; at an AUTO root or in the user's own plan the run
  stops for the user, who rules it with this verb and starts the run again. Before, such a node re-validated until its
  bound ran out.
- `set_mode(bounds=, max_iterations=)`: a project sets how long each waiting state may last and how many rework rounds
  its nodes get — the project's question, not the server's.
- A newer gfso on PyPI is told to the person once (`doctor`, and the user-agent's first call); `GFSO_NO_UPDATE_CHECK=1`
  turns the asking off.
- Python 3.14: `requires-python` is `>=3.11,<3.15` and CI tests 3.14. Every compiled dependency ships a cp314 or
  abi3 wheel for Linux and Windows, and the suite passes on it.

### Fixed
- `revise` through a door is signed by the call's credential: an omitted signer reached the engine as no one, and
  every credential's revision was refused as not its issuer's.
- On a phone the graph answers the finger: a drag begun on a node pans and opens nothing, arrows stay unlit under a pan
  and an arrow's tip opens beside the touch, a part's tag (now marked ↓) answers a press at once over a wider zone and
  goes down, moving between parts and a double tap's framing are drawn in place, a node chosen in the In work list
  opens its panel with «Show it on the graph», a report's date no longer breaks a letter a line, and dragging the
  bottom panel leaves no undrawn strip under it. On the projects list the sign-in hint takes a line of its own, so the
  search and the count are whole, and a note on the machine's reading wraps instead of being cut.
- An MCP bridge whose server was stopped answers every call while it is gone and reconnects once it answers: it used to
  give up at once and stay alive answering nothing, every later call waiting for the client's own ceiling.
- An MCP bridge ends when its client ends the session: it stayed alive holding its lease, which kept the shared server
  up.
- A roster file removed by hand reads as an empty roster: the roles it held stayed in memory and were still handed to
  the next node.
- A dispatcher that is stopped cancels the re-asks it had scheduled and schedules none after: they used to wait out
  their delay behind it on threads of their own.
- What the customer's notes on a plan require reaches its criteria, or the round says what did not (FM-1.f, §8.3).
  `refine_plan` reads every note's requirements as obligations, with the question the review asks of the goal,
  and hands them to the round. After the round the review decides them against the pinned checks. One no pinned
  check probes is named in the answer as NOT ANSWERED, the note not spent, and stays among the review's open
  obligations, marked `of = "note"`, for the next round and the go. The reviews read the goal alone, so a note's
  `sub` that no criterion carried was seen by nothing, and the run delivered an engine without it.
- A refused call leaves no project it made: a refused `set_mode` (or any refused verb that may make a project) on a
  new name used to make one, an empty graph listed among the person's, on the HTTP and MCP doors alike. On the MCP
  door a verb that does not author (a read) no longer makes the project it names; it answers "no such project", as
  the HTTP door does.
- A root whose result does not land keeps no idle containers while it is tried again: its project's containers end
  between tries, and each try starts what it needs.
- `plan` and `refine_plan` hold the plan's whole text up to 400,000 characters, and the MCP door declares a room of
  500,000 for it, which Claude Code applies in place of its token cap. At 80,000 a coreutils plan (88–105k) went
  by path alone, and the customer met permission prompts reading the file.
- `gfso doctor` reads the entry a session in this directory starts: a stale entry (a directory's own, or the user's
  naming another installation) that connects is no longer reported as registered, and the line names how to reach
  this installation. `gfso setup` no longer tells the person to restart into a session that would start a
  directory's stale entry.
- A move offered in `next_steps`, `get_task` and the other answers that offer one never names a `reopen` that R′'s
  gate refuses: it is said refused, in the gate's own words.
- `gfso wait` returns at once on a stop the system made for the user to lift (a disk bound under AUTO, a refuted plan
  of theirs) that stood before the wait, as it already did on one made during the wait.
- A cancelled MCP call no longer ends its whole session. A call the client cancelled while the verb ran returned as
  if answered; the SDK, its cancel already answered, answered again, and its assertion closed the session with every
  call in flight, which the bridge reported as a server restart. The bridge now says only that the connection broke.
- A part whose pinned checks import a module another part writes, that part not before it, is a finding when the
  plan is written (§2.7): the import is read from the pinned files themselves, whatever `runs` declares. Such a plan
  started, its parts blocked, and their checks were rewritten after delivery.
- The machine issuer no longer promotes a producer for code a sibling writes that the blocked part's own checks
  run; the refusal names the remedy (re-pin the part's checks over its own code, or the seam).
- A `refine_plan` round whose review still finds open the root criterion its note named, or one the round added,
  says NOT ANSWERED and spends no note.
- `gfso log -f` flushes each line, so a follower read through a pipe gets events as they land.
- A stop or start from the page of a project with a mode is recorded as the person's, not the server's agent.
- A refused verb's own text reaches the agent over MCP: every verb's answer type admits the refusal, which the SDK's
  validation of a list-typed answer (`decompose`) had replaced with a schema error.
- `gfso setup` stays under an agent's two-minute shell call: the agent image builds in a process of its own, setup waits
  a bounded time, and the next `gfso setup` waits on that build rather than starting another.
- `gfso wait` answers at once when the run is stuck or stops while waited on; a wait the server
  refuses (an unknown project) says so instead of "no server answering".
- A standing finding from a past round is re-run on the delivery in hand: a kept script that entered its own round's
  copy of the delivery judged that copy, and refuted every later round.
- A member of a scope whose top no longer holds all of it is validated on its own; it had waited in VALIDATING with no
  validator.
- A validation that lapsed offers its issuer no cancel: a re-ASSIGN keeping the contract re-presents the delivery.
- A pinned check naming a placeholder nothing fills (`{exec}`, `{workspace}`; only `{inputs}` is filled) is refused at
  admission, naming the check; a plan file carrying one is refused at the go until the check is rewritten.
- A refine round is handed the review's verdicts on the root criteria the parts do not secure, and its answer says
  NOT REPAIRED where it left one so; a round whose note stays open says NOT ANSWERED, and the plan's answer then tells
  the customer the note is not spent.
- A finished goal frees its roles; a session handed a node another session worked is told what that session did; a plan
  is placed for the executor that will do it, and a plan the go would refuse says so when it is written.
- A question about a large graph no longer copies it at every step: reads are kept until the next write and the
  graph's own walks read it without copying. On a 408-node graph the page's graph read went from 1.4 s to 0.03 s and
  `next_steps` from 24.5 s to 0.4 s. A test counts the whole-graph copies one question makes and holds them equal on
  a small and a large graph.
- A project its parties worked in is no longer offered for deletion as one that "never ran": a graph people hold
  calls no model, and the rule read spend alone.
- What `register_agent` and `list_agents` say of validation — which validator will validate a role, what a validator will validate —
  is read within the role's project, as the dispatcher binds them: it named another project's validator in the same
  directory.
- A plan's part whose pinned check runs another part's result is found waiting on it before anything is built, read off
  the checks themselves and not only the part's own `runs`: a `./` path another part writes, or the program built of the
  source it writes, is that part's; a program no part writes runs what every other part probing through it says it runs.
  The finding goes to the authoring's repair round, as a declared `runs` did. The c_compiler plan's plumbing said
  `runs: []`, probed `./c_compiler`, waited on nothing and stood BLOCKED five hours; a `runs` entry under the parent's
  id (`root.lexer`) is read as the part it names, where it was read as none.
- A settled node is not reopened — by `reopen`, `revise`, `edit_criteria`, `edit_accepted_risks`, `reassign`, a split's
  re-admission re-issuing it or a raw `signal` ASSIGN; it is asked before the signal is queued — while
  the place its project's volumes stand in does not answer (a volume gone, or Docker down): the node, its verdict and
  its reopens stay, and the refusal names the cause and the lift: bring the place back, or past a volume gone take the goal up again
  as a new one from `gfso/<project>/accepted`. It used to erase the verdict, spend the reopen, and stop the project
  "place down" at the node's first round. A project working on the host is not asked.
- A goal's close removes its validation and contact rounds and its temp from the project's directory (in its volume
  or beside the base): nothing reads them past the root's PASS, and a finding's files the record kept are laid again
  from the record. The base, its read copy, a place that did not join and the sessions' state stay.
- A plan the planner authored as one part logs "one part — the goal is worked whole and checked by its own
  criteria", where it logged "nothing was built — no verdict to give".
- `gfso setup`'s last instruction to the client says a task the person asked gfso to do is not done in the session
  before the restart, by hand or through `gfso run`: told «install gfso and do …», a fresh client wrote the file itself
  and said done before its tools came.

## [0.3.0] — 2026-11-07

### Added
- A plan is a file of its own before any project exists: `plan(request, model)` authors and reviews it with no project,
  `refine_plan(plan, note, model)` answers a customer's note by what the round changed and reviews it again, and
  `auto_decompose(plan=file)` is the go, which builds the project from the file as it stands or refuses it naming why,
  never repaired by a model behind the customer's back. A refine round sent a refused file repairs those refusals first.
  The format is `gfso-plan/1`, a `.gfso` TOML file whose form is checked at every level (`docs/PLAN_FORMAT.md`). The plan's
  author can run on a model of its own, `set_mode(planner_model=…)`; the review, the issuer and every other role stay on
  the system's.
- Each session's work holds a disk bound of its own, over what it adds to the directories its containers write and to their
  layers: `GFSO_NODE_DISK` (20 GiB) and `GFSO_NODE_FILES` (1,000,000). Past it its containers are removed and its
  directories kept; a validation's build so ended fails its delivery with the bound named; what the system itself writes there
  counts for no session. An executor's or a consent session that left no answer while its place's own directories hold
  more than the bound parks the node at once with that cause, spending no retry: the page's step offers cancelling it, the
  machine issuer is told that is its one move, and where only the user can lift it (an AUTO root, a part of a plan they
  handed in) the run stops saying so. `SECURITY.md` says what this does not hold.
- For developers: the default test suite runs no container and takes about two minutes, its temporary files in `.tmp` at
  the main tree's top. Live tests run only with `--live`, or `--live-group <name>` for what a change is about, one at a time,
  and a real container started outside them fails its test. CI runs them in Docker on the product's own
  image, red when none passes.
- Any model provider: a model spec `provider/model` per role (`ollama/…`, `deepseek/…`, `openrouter/…` and other
  OpenAI-compatible presets, a user's own by `GFSO_PROVIDER_<NAME>_*`, a third party's class by the entry-point group
  `gfso.providers`); agent roles over a chat API run in the system's own tool loop; `gfso provider-check <spec>` names
  the roles a provider can hold. `GFSO_PROVIDER=generic` keeps its meaning.
- The package's summary tells an agent how to install it: `pipx install gfso`, then `gfso setup`;
  `gfso setup` starts an installed Docker Desktop whose engine is down and waits for it, `gfso doctor` names the
  command that installs Docker where there is none, and `gfso setup` ends by saying what is left for the person.
- README is the product's page; the theory moved to `docs/THEORY.md` and every result row to `docs/RESULTS.md`. A running
  Claude Code does not load a server added in it: `gfso setup` ends by telling the person `/exit`, then `claude -c`.
- `gfso credential claude --sign-in` opens a window where the person runs Claude's own `claude setup-token` and pastes
  the token at gfso's hidden prompt; it never passes the chat, and gfso says where it keeps it, what uses it and how
  to remove it; `gfso credential claude --wait` blocks until it is held. A Claude credential pasted twice or with text around it is refused; what was kept is shown by its
  start, its last four characters and its length.
- One place for every provider's credentials: `gfso credential <provider> [--kind token|api] [--name NAME] [--remove]`
  (the value on stdin), `--use NAME` and `--order A,B,…`, and `GET`/`PUT /api/credentials[/{provider}]`, never answering
  with a value. A provider holds several named credentials, one active; the Claude Code provider takes a subscription's
  token or an API key, reads the one in force at each call's start (a moved pointer reaches every new call, calls in
  flight finish on theirs) and, when one's limit or sign-in refuses a call, marks it spent until the limit lifts and
  runs the call on the next in the order — the project stops only when every one is spent. Every `llm_usage` row names
  the credential its call ran on. `gfso provider-check` fails the agent roles when a tool's shell can see a credential.
- A project's container network can be narrowed by its user, `set_mode(network="off" | "open" | {"mode": "allowlist",
  "hosts": [...]} | "declared")`: the more closed of it and the operator's declaration is in force at once, never wider;
  `set_mode` without a mode changes only the project's settings. `/api/metrics` serves each metric's grade (canon §15.8)
  and which of them call a person. A project's containers carry Docker Compose labels, so Docker Desktop shows them as
  one stack subgrouped by role.
- A project's run has one state — running, stopping while its sessions finish, stopped — set by `stop_project` /
  `start_project` on every door and by the page's Stop / Start; `next_steps` carries `run`. While stopped no session
  starts, no timeout fires and the project's clocks do not run. A server's start leaves every project that stood stopped
  by the system until its own Start, and the project list says so before it is opened.
- Tech reports: a system role may report a defect of the system itself, outside the twelve signals, read by
  `tech_reports`. A question the system owes (a dispute, a decision, the plan) that stays owed past 30 min or past its
  free answer count is reported once per node version.
- Container execution: a role may name a declared execution (`register_agent(..., execution=)`, the server's
  `executions.json`), and the project's work then runs in Linux containers; the declaration's `network` is `open`, an
  `allowlist` (TCP 443 to the named hosts through one gateway) or `off`, held by the kernel. `gfso export-places` writes a
  project's places out of its volumes whole.
- `GET /api/resources` reads what this installation holds in Docker per project and node — containers by role, node and
  agent, standing or busy, their CPU and memory, the volumes' sizes, each reading's `read_at`, the `gfso.project_id` its
  volumes carry; `DELETE /api/resources/orphans/{id}` removes the volumes of an id no project record carries. The page
  shows it in the deck's resources view and in the project list's head, and says so when Docker does not answer.
- An executor's session is handed over before its context outgrows the window: at the ceiling always, at the role's
  budget at a point it has checked. The Claude Code CLI runs the system's `PostToolUse` hook, which reads the context
  after each tool call; the fresh session opens on the packet, the session's own note and the place's machine state.
  Before a session the system runs the node's pinned checks once in a copy of its place and hands it what they printed,
  as an observation (a project may switch it off).
- A pinned probe marked `exact` is run by the system on a fresh copy of the delivery before any validator; an output
  that differs fails every criterion resting on it.
- `auto_decompose(spec, open_plan=true)` hands a plan in open. The machine issuer can give a child the parent's own
  probe by its id (`criterion#hex`), copied whole with its inputs.
- A validator records what it saw beyond the criteria as `outside`: it fails nothing, and is asked once of the issuer
  who holds the split, answered by a split move or `decline`. An executor is told from its first round when a defect of
  its contract is a CHALLENGE and what one buys.
- `GET /api/tasks/{id}/verdicts` serves every verdict a node received with each criterion's value; `llm_usage` rows
  name the session note a handed-over round wrote.
- The web UI: a run deck under the graph (what runs and what waits, timeline, Progress along the plan's split, Spend,
  Models with cost by token kind and context fill, Quality with each metric's grade, Events, resources); a live feed
  in place of polling; a key under «?»; a node panel with criterion histories, the signals the engine admits to this
  person under a mode, and a challenge's acceptance that can retire findings with its why; counts as marks of their own;
  a layout for phone width; a plan too large to read whole folds its parts under a tag that counts what they hide; a
  project that never ran can be deleted from its page; a delivered goal says on which branch, or in which directory, its
  result lies (`get_graph` `landed`); the address with no project lists the projects and opens none.

- `docs/e3_rows.csv`: every counted row of the pre-registered table, with its build, contract, time, cost and second number.

### Changed
- `use_project` and the go tell the client that the person does not see a tool's answer, and to type the link in its own text
  at once. The MCP SDK's floor is 1.19, the first that lets a tool's listing declare the room for its answer.
- The answer of `plan` and `refine_plan` holds the file's whole `text` beside its `path`, up to 80,000 characters (the MCP door declares the room for it), so a client
  reads the plan with no prompt about a read outside the person's folder, which stalled an absent person's path before the go.
  The file, now the text's exact bytes on every platform, stays what a note and the go take. A call joining one under way keeps
  the `say` an earlier answer's door had moved away.
- On a phone the page's header is three rows whatever the names' lengths, a folded part's tag stays on its node, and the
  browser's Back closes what is open layer by layer before it warns once of leaving. The page's door compresses what it sends
  (not `/mcp`), answers 304 for a file the browser holds and reads the graph without the next steps where the page does not
  ask for them.
- A split into one part is authored as the leaf it is: its criteria are the node's own, so a small task is not validated
  twice over.
- The log says who decided, apart from who signed: `by_system` on an audit row marks a move the system made in a role's
  name, as an answer to a dispute at a root under `auto`, signed by the goal's issuer as the seam requires. A customer's go
  and a party's own signal carry no mark; a row written before the mark reads false. The page names the system as the
  mover of such a row, its signer only the name it signs under.
- The attached agent's whole path stands in the first 4000 characters of its instructions, where a client cuts them,
  the branch to make when an executor runs on the host included, read at the go.
- Under `auto` the MCP door refuses an `auto_decompose(request)` that would make a new root: the go is a plan file the
  customer read (`plan`, then `auto_decompose(plan=path)`); a second goal goes to a fresh project.
- The plan gate's re-check asks whether a pinned check probes what an obligation's own words name; another disguise of what
  a check refuses is that check's residue. A leaf's obligations are said once and not repaired at authoring, and a place
  holding nothing runs no check before its first session.
- The agent attached over MCP says what GFSO gives and needs, makes the repository itself, states `auto` with every role on
  `claude-haiku-5-5` as its recommendation rather than asking (`solo` and `semi` on request; the mode's lock is unchanged),
  reads the plan and gives the go, and writes the project's link in the chat. `start_project` answers with that link
  too, and a verb's link names the project it acted on however the session came to it.
- A part's place starts from where its whole stood when the part entered the split, its producers coming by their Dep
  edges, and what a session reads as the base holds no delivery: a sibling's work reaches it by the plan, not by the order
  the parts started in. A plan that relied on that order meets the missing edge at contact (a BLOCK, or a FAIL), and
  siblings editing one file conflict at the join for the whole to integrate.
- A provider over a chat API runs its commands where a client's run, apart from the system's calls and on the action
  record; a build, a check and such a command find the image's programs, the system's own calls the system's; a project's
  model door listens on a port of its own; what a program prints reaches the server to 64 MiB a stream; a `unittest-checker`
  is refused for a project in a container.
- A node that passed and joined, or was cancelled, holds no container, its directories and CLI state kept; a node reopened
  later starts them again. A stopped project's containers end once nothing of it runs, its volumes kept. An idle server
  holds none either: its memory watch keeps a reader only while work stands on the machine.
- The Level-2 check reads a node's goal from the goal alone and decides each obligation against what its validation runs:
  its own pinned checks and its mapped children's, with the files they feed. A criterion added over checks already pinned
  on the node is refused as deciding nothing new. A conflict with a settled child of the node's own split is reported
  beside the gate's verdict rather than gating it, and shown to the issuer with what decides it: a new pinned check of the
  contested behaviour on the live child.
- A pinned exact check that does not finish within the system's per-check bound decides nothing: its criterion is
  undecided, no PASS over it and no rework of honest work, and its issuer is told to re-pin it or cancel. A built delivery
  the system cannot copy for an exact check FAILs that check, its cause said.
- A model call runs only on a credential its provider holds, never on the machine's own login; a spent API credit is its
  credential's limit, moved past like any other.
- A refused `promote` or `resplit` names the move that fits: two parts that need each other are reshaped by the parent's
  issuer, and a split that as a whole does not carry the goal goes to `refine`.
- The page's design: one 48 px bar carries GFSO, the project, the goal and its mode, the run's state as a dot and words, and
  every control as one button in sentence case; a node's panel opens on one state pill and a grid of its properties; the
  five kinds of session are one ramp of filled tones in Spend and the timeline alike; a part closed by FAIL wears the FAIL
  cross and is not done in any view.
- On a phone one rule answers every tap: a first tap on a thing with a tip shows it, a second on that same thing acts, a
  thing with no tip acts at once, a tap elsewhere or a scroll clears it, and a press held on a control shows its tip. The
  first screen answers what runs and what waits, the strip's red first; a time view opens at its latest with its names kept
  at the left; a node's panel closes with the browser's Back. A mouse is unchanged.
- The graph folds only a plan too large to read at a readable zoom, decided on the whole plan whenever its nodes change. A
  fold counts what it holds by the looks the drawing gives a node: at work, waiting on a decision, contested, by hand,
  closed by FAIL, failing now. A click or a tap unfolds it, a pan begun on its tag unfolds nothing, and a push keeps a view
  the reader has touched.
- No figure on the page waits for a reload: an open page re-reads what each pushed line changed, the plan's record moving
  included; what runs now is timed in place each second; a quiet run turns stalled and a deadline red at their own moment.
  The header says «nothing needs you» only where the engine calls no one.
- The page says one thing one way: «cancelled», «passed on» and every other state in its own word on every view, a moment
  against a day the reader has, a count as its own mark. A stretch on the timeline passed from session to session is drawn
  as its sessions, each piece and each cut saying its own on hover, the session's context against its budget and its model's
  window. Beside a node's panel Spend and Models keep their layout and the time views scroll.
- A model row's cost split weighs a cache write at the price its sessions paid and draws what it cannot price as one
  «Not split» part saying why; sessions with no cost are one «N unpriced» mark.
- The resources reading says, for each of containers, stats and disk, when Docker was last asked and why it gave nothing
  then, so a page tells "not read yet" from "Docker does not answer".

- No provider key is read from the environment (`<X>_API_KEY`, `GFSO_PROVIDER_<NAME>_API_KEY`,
  `GFSO_GENERIC_API_KEY`), and `GFSO_BILLING` is gone: per-token billing is an `api` credential of `claude`. No process
  the system starts inherits a key or a token but the model's client on this host, whose tools are scrubbed of it where
  the host can (on Linux, with bubblewrap); in a container execution not even the client holds it — the project's model
  door does, and the client only the door's key. A container's `env_file` is optional and refused if it names a
  credential.
- A refused authentication (the account signed out, a key refused or missing) and an execution place down stop the
  project as the account's limit does, and every door names which of them stopped it.
- A continued round of the Claude Code provider books its own cost, not the whole conversation's.
- A root handed to another holder keeps its issuer: no executor becomes the issuer of the root it executes.
- A step's `role` is read by one rule: a split owed, a plan repair and a plan check are the executor's own act.
- A Dep edge is no criterion of its consumer: a `dep__` entry that pins no check declares the edge and is left out of the
  node's verdict on every door (a seam that pins a consumer-side check stays a criterion). A node's PASS/FAIL and failed
  list are computed from the validator's per-criterion entries; the validator is no longer asked for a verdict word.
- A declared Dep edge is a record of its own, with its glue, written by the act that declares it — a split's admission
  (`decompose`'s child `deps: [{from, glue}]`), `add_dependency`, or a criterion whose check reads the producer's
  result — and no longer an entry of its consumer's criteria: node criteria lists carry no bare `dep__` entry, and an
  edge is not deleted by a revision that leaves it out. `add_dependency` without `check` no longer re-offers the
  consumer (unless its supplied deadline must move). A `depends_on` entry with no check is still read on the wire, as
  the edge it declares. A database written before is migrated when it is opened — each such entry becomes its declared
  edge record, logged as a migration; no conjunct of V changes.
- No count of answers cancels a node any more: a contract version ends by its deadline, a node by its issuer's act.
- Under AUTO a plan the user handed in (`auto_decompose` with `spec`) is theirs: the system adds to it and never
  re-splits, re-pins or cancels it; where contact refutes it the run stops with the reason and the user's way out. The
  system never cancels the user's goal.
- A node's place is a repository of its own (a clone sharing the base's objects), its delivery fetched back by name; a
  DELIVER records its commit, and what joins is the commit the PASS accepted.
- With no mode set the system answers disputes at a seam only; a dispute a node's own issuer raises is its holder's.

### Fixed
- A validator is told what an exact pinned check is and what the system saw of it: its packet marks every exact check,
  says how its output is compared in the words its author is given (`procedure.EXACT_READ`, whitespace runs as one), and
  says what the system's own run of it on this delivery observed — matched, or what it printed, or why it could not run.
  Its prompt says a matched exact check holds, and that what it believes beyond it, a line layout say, it shows by a
  probe of its own. Told only "must show: a ok", a validator read the pin as a substring and failed a node six rounds
  the system's runs had matched.
- The issuer rules on a dispute over what the validation laid: its turn lays the parts' pinned inputs as well as the
  node's own and shows each finding's command over them; a finding is named by its hash, so a dispute naming it under
  one criterion lets the ruling retire it under every criterion it stands on, and a bare hash retires all of them; an id
  the ruling names that stands nowhere is refused by name, not dropped; and below the root the issuer is told, as at
  an AUTO root, that retiring a finding over a settled part's pinned check stops that check under its criterion.
- A field written beside a transition keeps both: the log's pump reads a node, moves its state and writes it in one step
  under the store's lock, as a caller's one-field write already did, so a review's verdict, a register or a mapping written
  in between is no longer put back by the pump's earlier copy.
- A part attached to a whole being validated is worked and in the result: a machine's PASS reads its active parts in its own
  step, and the delivery is presented again. A part arriving after that PASS attaches nothing, its parent settled (§12.7), so
  no node stands DONE over an open part under `auto`. Nothing in the system reopens a settled node, and the directive says so.
- A machine validation of a whole starts after its issuer has had his say on the question standing on it. A question still
  unanswered when the node above it closes is named beside `complete` (`questions_left_standing`) and at the goal's end.
- A node whose forecast did not hold (ESCALATED: its deadline or rework bound spent without a PASS) is answered by its
  issuer, the decomposer of the split above it: a new contract, the split re-made in one admission (`redecompose`: it
  leaves, the children he names replace it, each due before the parent), or a close; a root has no split above it. A
  dependency order contact refuted is re-cut by its split's decomposer, no longer merged into one child by the system.
  Nobody splits another's node: the issuer's `split`, a merged node's inherited size and the one-part refusal are gone.
  The executor is told that a contract's size is no defect: work larger than one session is worked, each session handing
  over to the next, and validated at its seam; a report that the work is too large is answered by the work going on.
- A write of one field of a node beside a transition no longer puts the node's old state back: a PASS or a DELIVER stayed in the
  log while the node read as before it.
- What a validator tried on its own is filed as a refutation only where its report says it refuted; and a finding of its own
  stands while it is reproduced: a later validator whose report ran a shell and names that very command, what it printed and why
  the finding was wrong ends it, on the record (`findings_not_reproduced`), and `return_finding` brings it back. A finding the
  work has since met stays demanded. A plan's criteria and its pinned checks are not such findings.
- On a plan the system wrote, under `auto`, a part's check that holds only while a sibling's work is missing can be ruled out
  by the system's issuer after a session that ran commands over the delivery, under the criteria it names and never the last
  check of one; the part stays as it settled and the verdict names what no longer runs (`checks_no_longer_run`). A check a ruling
  left running stays demanded and its `FAIL` stands. A plan handed in stops instead.
- A `docker run` cut by its time while Docker was still making the container no longer leaves that container standing with its
  mounts after a removal that answered 0.
- A goal over holds no container: every node settled and the result landed, its project's containers end as a stopped
  project's do, its volumes kept, and a reopen starts them again; and a node's end takes its validations' rounds with it, which
  filing a finding had started again. A run's whole stack stood idle past its root's DONE until the project was stopped.
- A validation's containers are named and labelled `validator`, the canon's word.
- A call in a container whose ending meets a Docker slow to answer still ends its client on the host; left standing, it held
  whoever read it, a `plan` for 24 minutes.
- `gfso setup` brings a registration naming another installation to this one, and says where a directory's own entry goes
  before it; `gfso doctor` reads the door by its name and its connection, not by the letters `gfso` anywhere in the list.
- A verb longer than three minutes is answered over MCP: the bridge took a silence for a dead session, told the agent the
  server had restarted, and the agent's resend paid for the whole plan again. It now asks its session; a call waits under the
  client's own ceiling and is answered past it, and the same `plan` asked again joins the one under way or reads the one written.
- The go on a plan with parts no longer stops on a second review of its own file, and a plan the system wrote stays open
  to contact after its exact build: a check of its own that contact refutes is repaired. A dispute a plan handed in closed
  cannot answer stops the run saying why, where it asked a model again with no line said.
- A note through `refine_plan` no longer loosens checks it did not name, and what a plan spends is on the book of the
  project that asked.
- A stopped project still knows its validator: the roster is published before the stop returns, where a finished run read
  after a server start that its validator was on no roster.

- A repair patch cannot end an authoring: what the admission refuses is taken back only when the repair rounds are spent,
  earlier the next round is told and finishes it; at the end a criterion goes back to its latest admitted text, one that
  never had any leaves and is said, and no mapping or seam is left naming what is gone. A patch re-emitting part of a split
  drops only what its findings name, and a null field keeps the plan's own.
- The machine issuer's moves on a plan the system authors land, and the Level-2 gate reads a checker's entry by its text, a
  word form reading as the one criterion it can mean.
- Each exact check reads a copy of the built delivery of its own, one command once over each set of inputs it is pinned
  with: over a shared copy or a key of the command alone, one check's run changed what a later one read.
- A tool-less model call that ended in an API error is asked once more, an agent run with tools never; a scope edit reaches
  a node in work.
- The machine issuer answers no question in a subtree `auto_decompose` is still writing: two writers on one split had
  ended the authoring.
- A part waits for the producers its whole reads, not only for its own: a node with declared dependencies no longer
  has its parts start before those producers pass. A declared dependency that would close a cycle — through a parent's
  wait on its parts, or on one's own ancestor — is refused where it is written, naming the cycle; an inferred wait that
  would close one is not taken, and says so in `waiting`.
- Every model session that ran is booked in `llm_usage`, whatever fails after it; a handover note quoting a phrase
  before a colon no longer crashes the session path (its cost had been lost and its chain restarted).
- A retried round no longer aborts its agent's own merge in progress: a join into a place where the agent's merge
  stands is left for later, and the agent is told its merge stands and not to abort it.
- A plan whose open findings keep falling is not reported stuck: both the time owed and the answers count from the
  question's last move.
- A plan's Level-2 review runs as soon as the machine issuer's fix changes the split; the issuer's answers stay rate
  limited after it. A promoted producer is read under the move's own key, a probe's files written as `{path, content}`
  keep their content, and a new probe naming a file its split already pins carries it — each had refused a correct move
  of the machine issuer, the refusal not naming its own correction.
- A project's settings have one carrier: the mode record reads them as they stand, so a network switch turned before a
  mode was chosen stays in it, and `set_mode(network=…)` stores the switch even while the execution's declaration does
  not read (the way out stays shut meanwhile). The page of an allowed host name served over https by a proxy in front
  (`tailscale serve`) may act, not only read.
- The context handover hook keeps a session's state whole when the client runs it for parallel tool calls; a torn state
  had read as "no handover armed" and let the session run on unasked.
- The page served over https opens its live feed over `wss` and names its project on load (it stayed blank, with no live
  updates); a long name with no spaces wraps where it would overflow, its whole text on hover wherever a line is cut.
- The plan's Level-2 checker judges a criterion by what its pinned checks decide, on the parent and the children alike.
- A probe a validator reports as not run (`ran: false`) observes nothing: it meets no demand and refutes nothing.
- A delivery whose tree holds a nested repository or a submodule, or whose files cannot be staged, is held at DELIVER
  with its cause, which the executor's next packet names; it had gone in without those files.
- Repeated FAILs over the same delivered tree no longer read as a node larger than one session.
- An executor's dispute after a rework that changed its place is ruled in a copy of the place as it stands, instead of
  waiting for a copy of the delivered commit that could never be made.
- A standing finding whose command enters the delivery (`cd <place> && …`) or reads `/dev/stdin` is re-run over the
  validation's copy, not shown as gone or raw; an issuer shown standing findings is told where their files are laid.
- A pinned input is laid down byte for byte; a multi-line expectation reads as one line, joined by ⏎.
- A chat-wire provider keeps a conversation the next round can send, learns a local model's window once loaded, reads
  llama.cpp's overflow as one and never takes a `<think>` draft for the answer.
- An attempt that a limit moved to the next credential counts as no session and no ending anywhere on the page.
- A project opened by many reads at once gets one engine.

### Security
- Docker is part of the installation: `gfso setup` builds the agents' image from the file the package ships and
  declares it as the execution `default`, which an executor registered without one takes once its project's mode
  dispatches work; `gfso doctor` says in one line each what of it is missing — Docker, a Docker Desktop of at least
  4.44.3 (CVE-2025-9074), the image, a model credential for a container.
- Unattended work — an executor's session, a scope's, a system-held parent's consent — runs on the user's own machine
  only with `"GFSO_LOCAL_AGENTS": "allow"` in `data/serve.json`; without it the project stops with the cause named. Work
  the person does in their own chat runs as before. A container runs none over a base that is no git repository with a
  commit, which has no places of its own.
- In a container execution nothing of the host disk is mounted: places, validations' copies, temps and the sessions' CLI state
  live in per-project Docker volumes, the base is the user's HEAD imported into them, and the root's accepted result
  lands as the branch `gfso/<project>/accepted`, a whole verified commit, the user's working tree untouched. The answer
  that starts the work says what of the repository the copy lacks; Git LFS files travel as content and land as pointers.
- Each session runs in a container of its own place: it writes there alone, reads the base, and sees no other place.
  Its commands run in a separate commands container of its own, apart from the model client, whose state they cannot
  write; the system's checks and git run in their own copy's or place's container. Containers are named role first.
- A provider's credential is held by the project's model door, never by a session's process; the door reads no request
  body before its key or past the provider's cap.
- A validation checks out the commit the delivery recorded from objects hashed again on its own side, every other input laid
  from the system's record; Git LFS files are judged on their content; a copy of a place not yet delivered has a git of
  its own. Every program the system hands Python by `-c` in an agent's tree runs with `-I`.
- A place's model client runs in a container apart from the one the system's commands over the place run in: only the
  client's mounts the place's CLI state, it has no git, each call loads no setting source, and its file tools may not write
  under its home. A validation's copy is built in a container mounting no client's state, ended before the validation's client starts
  in a fresh one.
- What a validation compares a delivery with is the system's own and read-only, and each exact check starts in a container of
  its own over its inputs laid afresh.
- The action record is out of a command's reach: every call the system makes into a container resolves through the system's
  directories first and an absolute shell. Each command's end line names what changed in the place while it ran, by a time
  no process of the agent sets.
- Under every switch nothing reaches into a session's or a validation's container; on its own network a session opens only TCP
  to its project's door and gateway, and `open` goes outward only, private, tailnet and link-local addresses and IPv6 shut.
- The model door reads each body as one strict JSON object, refuses any other, sends on its own re-serialization, and
  passes no file nor container the account holds.
- The agents' image is built on a base named by its digest, with a CLI binary refused unless its checksum is the file's; the
  host's fetch of the accepted bundle checks every object where git is 2.46 or newer.
- Every container is bounded in memory and processes (4 GiB, 4096 by default; `GFSO_CONTAINER_MEMORY`,
  `GFSO_CONTAINER_PIDS`), and, where Docker's cgroups are cgroupfs v2 (Docker Desktop's; under a systemd driver each
  container is bounded alone), all of the system's containers on a Docker together in three quarters of its memory. Past 85%
  of that ceiling a running server ends the containers of the one node's work furthest over its share, before the kernel
  chooses; a validation's copy, build or exact check so ended is no verdict on its delivery.
- What the server reads of a place as a file or a directory it reads to 64 MiB, past that not read.
- The reader of the places a plan is made from works beside the base with a model-client state of its own.
- The server answers only its own host names (`gfso serve --host`, `GFSO_ALLOWED_HOSTS`), refuses cross-site writes,
  gives a foreign origin reads only, and pins its CDN scripts by subresource integrity. `SECURITY.md` says what a
  container execution holds apart and what it does not.

- The page runs no script but its own and its pinned library's, by a Content-Security-Policy under its escaping. A Linux
  Docker Engine whose internal network leaks name lookups (CVE-2024-29018) is refused at setup and at every start, as a
  Docker Desktop below its floor is.
- Where each session reached by network is on a record the system writes, the same under every network switch
  (`gfso network <project>`): a listener of the system's own, sharing nothing with a session, writes each container's
  destinations and the names it asked, and a container's code starts only once it stands. A flood from one container costs
  that container's lines and says so under its name. `GFSO_NETWORK_RECORD=off` runs without it; `SECURITY.md` says what it
  does not see.

## [0.2.0] — 2026-10-15

### Added

- **`auto_decompose(spec=…)` builds a plan already authored.** A plan read off one graph (`extract_spec`)
  builds into another as it stands — the same builder, with no search and no authoring call — so one plan
  can be executed twice, under two modes, and the executions compared with the plan's own price in neither.
- **The user-agent dispatches the nodes it holds.** `set_mode(..., perform="dispatch")`, the default in solo and
  semi: the user-agent consents to each node it holds and stays its executor, and the system performs the node in a
  clean session of the project's registered executor, started only after that consent, in the node's own place, with
  every signal in the holder's name; `next_steps` tells it to wait rather than build. `perform="in_chat"` keeps the
  user-agent doing the work in its own chat. Solo with dispatch needs one registered executor of the project.

- **`unregister_agent`** takes a role off the server-wide delegation roster, on every door the roster
  verbs are on. Until now roles could be added and never removed.
  - With `workdir`, the role goes only while it still points at that directory.
  - Without it, a role another project registered is refused.
  - The answer names the live nodes the role carried or issued.

### Changed

- **A rework order shows what the next PASS runs.** The reason an executor is given for a FAIL that still stands no
  longer includes a run of a pinned probe its contract's revision withdrew, a finding its issuer retired, or one that
  cannot run over the inputs the validation lays down (the node's own and its parts'), nor an observation made only
  through such probes; the issuer reads such a criterion as not demanded. Shown as an order, such a probe was disputed
  until the node was closed by its answer count. A machine issuer's acceptance that installs no change and retires
  nothing is refused with the reason, a finding may be named by its hash where no other standing finding shares it,
  and a child a repair adds carries the corpus its node or split pinned under the same criterion and probe command;
  the probes the next PASS no longer runs are named to the executor as settled.
- **A criterion whose every pinned probe is a literal `echo`, `printf` or `true` is not admitted.** Such a procedure
  cannot come out false, so the criterion forbids nothing; the contract is refused where a contract is installed, with
  the commands named. A constant beside a probe that runs the work is still only noted. A plan's author had pinned
  `echo` lines as the whole procedure of every criterion of a root.
- **A goal's first plan, written by the system, is written from the work's place.** Before it, a read-only run in the place where the
  work will be done names the files that define it — the statement, the interface, the stubs and build files — and
  their text enters the goal's contract verbatim, `Makefile`-like names included. Given a customer's summary that named
  no file, the plan's author had never seen the program's name, input or output.
- **What writing a plan spends is recorded on every path.** A build that raised took its calls with it, and a row's
  ledger showed no plan while its author and auditors had spent $0.56.
- **A model subprocess has room for a long reply.** `CLAUDE_CODE_MAX_OUTPUT_TOKENS` defaults to 64,000 in the
  environment of every model run; the client's default cut a plan of fourteen parts, and only its re-emission was kept.
- **A dispute naming a probe by its hash disputes it wherever it stands.** A finding's hash is its probe's command, so
  a hash written bare, or after a criterion spelled otherwise, names every standing finding that carries it; a full id
  still names only itself. A machine issuer's ruling lands the findings the dispute named and leaves the rest demanded,
  instead of being refused whole. One probe refuted under two criteria was disputed by its hash, every ruling on it was
  refused, and the node was closed by its answer count.
- **A structured reply that wrote a top-level field inside its last entry is read.** Where a field the schema keeps
  only at the top appears deeper, the containers left open are closed before the comma that precedes it; a reply cut
  short or broken any other way is still unread, and what is read is still held to the schema. A validator batch
  closing its last probe list and going straight on to the report's own fields was run again whole.
- **An empty entry about a non-criterion no longer voids a validation report.** A `pass` entry with no probe,
  behaviour or divergence under a name that is not a criterion observes nothing and is no conjunct of the verdict; an
  entry under such a name that carries any of them is still refused as answering another contract.
- **An unreadable batch is run again alone.** A validation cut into batches runs a batch whose report does not parse
  once more inside the same validation, instead of the whole validation running again — a root of seven batches was
  validated fifteen times in an hour, each time one or two batches' JSON short of a bracket. The run again works in a
  fresh scratch place of its own.
- **A report on a revised contract is not applied.** An executor session that began on one version of its node's
  contract signals nothing when the contract was revised while it worked — no ACCEPT is sent for the executor and no
  delivery answers a version its session never saw; the node waits under the new version. What that session wrote is
  committed in the node's place as work under a superseded version, never inside a later delivery, and a node gets no
  second session while one is still running in its place.
- **A part's pinned check is observed once for every criterion that rests on it.** A whole's validation still runs
  each done part's pinned probes over the whole's delivery; cited as holding under any one of the criteria resting on
  the part (and failing under none), the observation serves all of them, and the validator's packet writes each such
  probe out once and names it under the others. Reports that had run and cited every part probe once were refused for
  not repeating it under each criterion.
- **A validation the system has taken on is in flight from that moment.** Waiting for a slot behind other sessions,
  it reads as the system's wait on every surface; it was offered to the node's holder as a move of its own.

- **Entering a project answers with the move its graph waits on.** `use_project` returns the project's mode and the
  next move, read the way every signal's reply reads it (`next`, with the same ownership filter). On an empty
  project with no mode set, the move is to ask the user for the mode before any plan; on a finished project, it says
  the graph is finished and that a new goal is a new root, rather than "Execution finished".
- **An executor writes only in the place it is given.** Every executor packet, for a node or a scope, ends with the
  system's place: write here and below, read any other directory the contract names, never write there. In a node's
  own checkout a path the contract names under the base is the same path here, and what the base holds beyond the
  commit the place was cut from is read in the base; the validator's and the machine issuer's packets carry the same
  reading of the base's paths.
- **A machine issuer answers from contact.** A dispute, an escalation, a block or a parked node is answered in the
  node's own workspace, as its validator works there: the node's pinned inputs laid down, its checks runnable, a
  shell. A dispute it rejects without having run anything is not taken and is asked again; a run cut before it
  answered is no answer; a check it writes anew keeps the files the old one was pinned with. Where no such place
  exists — no directory, or a provider without agent runs — it is asked as before.
- **A covering part closed before its whole failed leaves the whole's split refuted,** so the failure opens a repair
  of the split instead of sending the whole's executor to do the closed part's work inside the aggregate.
- **A validator that returned no verdict twice is asked again in 30 s, not 10 min** (10 min where no model ran), one
  rule for a node and for a scope.
- **A validator's report is judged whole, every part of it.** A report over several nodes, and each batch of one
  node's long contract, is a verdict only where its word is PASS or FAIL and agrees with its own entries; a node's
  verdict is the conjunction of its batches' decided words, in any order. A report whose word decided nothing used to
  be recorded as PASS on one path and refused on the other; a retry after a refused report now reads what it saw
  over the entries it kept, so a kept "pass" no longer hides a fresh "fail".
- **Which criteria a child covers belongs to its parent's split (§2.4).** Mapping, re-mapping or rebuilding coverage
  re-admits the split and revises no child — a child in work keeps its work, a delivered or passed one its delivery
  and verdict. What reads "the coverage changed" — reopening a settled child, a parent's re-delivery after a FAIL over
  passing children — reads the logged admissions.
- **Every new version of a contract resets its rework budget (§12.15),** one that changes no field included.
- **q_Dep and q_D count what the log recorded, whatever the node became later (§15.4):** a declared dependency of a
  cancelled consumer stays counted, and a whole that passed stays in q_D after a reopen. A dependency a later version
  drops stays declared; a dependency record keeps whether its pair was declared before the block that first named it,
  and a refuted one is kept and marked rather than erased, so a pair a block named first is never counted declared
  and a repeated block reopens it (§15.5). Dropping a discovered dependency closes its record instead of erasing it.
- **A system-held node's decomposer can challenge its own contract (§11.5).** A defect the plan gate holds that no
  split can repair — the node's criteria jointly unsatisfiable, one no procedure decides, a requirement of its goal no
  criterion writes — goes to the contract's issuer as a CHALLENGE. A rejected one is shown to the next plan turn and
  spends the plan's budget.
- **A criterion's verdict word has one reading.** `failed` reads as `fail` everywhere (a word read as a fail costs at
  most a round; read as a pass it could close a node, so `passed` is not a pass); a criterion a report speaks twice
  passes only if every entry says pass.
- **The server's build fingerprint is the same on every platform** for the same source bytes (files were ordered
  case-insensitively on Windows and byte-wise on Linux).
- **The HTTP door answers in the shape every door does.** `/api/holes` → `{holes, count}`; `/api/usage?detail=true`
  keeps `calls` a count, the rows in `calls_detail`; `/api/tasks/{id}/actions` → the `available_actions` answer
  (names and the reasons a move is missing); `/api/metrics` adds `q_T_from`/`q_V_from`; `/api/graph` nodes carry
  `name` (was `label`), dependency edges `discovered`; a node read carries the same fields as `get_task`
  (`criteria[].depends_on` was missing over HTTP; the deprecated `accepted_risks_detail` alias is gone).
- **The core distribution is checked by what it ships:** its closure test reads every import, relative ones and
  `from gfso import x` included, against the modules the wheel contains, and drives the protocol with no site, so
  a module left out of the wheel is no longer served from the repository.

- **Deadline coherence follows v4.1 §11.5 and §12.10.** A crossing along a dependency, and a child's deadline not
  inside a live parent's, are refused only by the admission that sets those deadlines, where a choice of them can
  order the edge; met afterwards — a revision, a re-issue, a dependency declared later — a crossing is CHECK-3's flag
  for the consumer's issuer and refuses nothing. An edge with a settled end is not read. A deadline already passed is
  refused at every door that installs a version, and the system's own re-issue writes its deadline inside the
  parent's.
- **q_T counts a challenge no rejection refuted (§15.4, v4.1),** read off the log; the system's issuer types the cause
  of every revision it makes, so its re-issues are not counted as capability mismatches. An accepted dispute keeps
  the rework bound in force.
- **A part that passes before its whole has begun joins the whole's place, not the user's base;** the base changes only
  by the root's join, and the graph says complete only once the root's result has landed there.
- **A split's ACCEPTED_RISKS register carries what STD-1 asks of every entry, and the split's own denial
  (§9.2, §9.5).** Each entry has its estimate — `p` in (0, 1] and `impact` — with its justification and
  invalidation condition, and may name the STD-3 component it accepts as a group, which meets CHECK-5 as a
  risk node does. Every split also states the odds of its own refutation at contact, `{denial: true, p,
  justification}`, from the recorded rate of comparable splits or the decomposer's estimate; CHECK-4 gates
  admission on all of it, and `auto_decompose` is asked for the denial with the plan.
- **A terminal's consumption is read off the log and, once logged, stands (§12.14).** A child its parent
  delivered over stays final through the parent's later FAIL; a re-admission that covers around a settled
  child, or a parent version that maps it to nothing, consumes it too; a sibling covering the same criterion
  from the first admission does not. Recovery past consumption is the issuer's re-decomposition.
- **A node an executor runs works in a place of its own when the project is a git repository.** The
  executors registered on one directory shared its live tree while the dispatcher ran them in parallel,
  so a validator's build could read a sibling's half-edited file: a false FAIL, or a PASS over a tree that
  was not the node's delivery. Where the registered directory is a repository's top, each node's session
  (or a scope's one session) runs in its own worktree, made from where its parent works and reused on
  rework; its delivery is a commit; its validation runs there; and a part that PASSes is merged
  `--no-ff` into its parent's place. A conflicting merge is aborted and the branch left unmerged, named
  in the parent's packet as the whole's integration work. At the root's PASS the joined worktrees are
  removed and the rest named. A directory that is not a repository behaves as before, said once.
- **A scope one executor session carries is run by one session and validated by one validation.** Where a
  registered executor holds a split whose whole was judged to fit one of its sessions, the dispatcher
  spawns nothing per piece: the scope's top gets ONE session, handed every open node in build order (parts
  before the whole, producers before consumers) with each node's criteria and rework feedback, and its one
  report is signalled node by node — consent top-down at the start, deliveries parts first at the end,
  with no piece self-settled. Then ONE validator run (batched across nodes as one node's contract is)
  validates every delivered node against its own criteria, pinned probes and regression lines; each
  node's own verdict is recorded through the same record every node's goes through, and the verdicts are
  signed parts first. A failing part fails every whole above it on the criteria mapped to it (a whole is not
  attained while a part fails), and the whole's rework says it failed through that part, not by its own
  check; it is re-delivered once its parts have passed, so a part's rework rounds after the first do not
  spend the whole's budget. A block the session reports on a
  node of its own scope is not signalled — that node is the session's own work; a scope whose split contact
  refuted gets no session until its repair; delivered nodes are validated without waiting for siblings that
  cannot be delivered now (a dispute, a block); a recorded verdict stands for a signature only while
  nothing it is built from — a part below it, a producer it reads — has been delivered again or failed since,
  and a consumer beside a failing producer waits for the producer's fix; a producer inside the scope no longer makes its consumer wait
  for a verdict, and the session is capped by the earliest deadline it holds. Nodes nobody judged, SOLO, and
  SEMI's held boundary keep their own sessions and seams.

- **A childless node judged larger than one session is split, not delivered as a leaf.** Above κ a node is
  not a leaf (§3.4) and its split is owed (§14.3): its executor's DELIVER is refused naming that, the lift
  being his own split (`auto_decompose` or `decompose` on the node); the issuer's PASS is refused on it only
  where the issuer is the executor. No executor session is spawned on such a node while someone will split
  it: where the system makes its executor's moves (AUTO) the split is made for it — the refine round on the
  node — and where its issuer is a person or the holder, his next step names the split.

- **An independent validation stands where one executor session's capacity ends — not on every piece.**
  The plan's author writes, in the same call, each piece's volume (the obvious count of what it writes and
  checks) and whether one session of the named executor builds and checks it; the node as a whole gets the
  same question. A split whose whole one session carries is that executor's own work: under a mode where
  the system holds it, its pieces keep the parent's executor, and they are validated once, at the scope's
  top, rather than each with a wait of its own. Past one session the pieces are seams as before, and in
  SOLO the top of every such scope is validated, not only the root. Nodes nobody judged keep today's seams.
  The executor's model is an input of the judgement, so the seams move with the model. Observing every
  delivery (`GFSO_VALIDATE_INTERNAL`) is now off by default and on for measurement: it made a task a bare
  agent does in under three minutes take 39 to 70, and what SOLO lacked was a validation at each scope
  beyond one session, not one per piece.

- **An observed divergence binds the signature where the node's issuer is its executor; at a seam the
  latest appointed record stands.** Where the issuer is the executor — an internal node, a self-issued
  root — the holder still cannot sign past the system's check: the refused party has lifts of his own
  (repair and re-deliver, or revise his own procedure). At a seam binding would leave the issuer none,
  since a revision needs the executor's re-consent (§14.4 (ii)); there the issuer's own observation
  (`record_verdict`) stands past it, and the earlier divergence stays on the node's ledger as a logged
  disagreement (§14.1). Only his, and only by hand: another run of the instrument, even one recorded under his
  name, does not undo a refutation.
- **A pinned probe the issuer withdrew leaves the node's regression set.** A pinned probe's run enters
  the set like any refutation; when the issuer takes the probe out — an accepted challenge that the probe
  was wrong, or a re-ASSIGN — its runs no longer have to be re-run to pass. That holds where the issuer is
  the node's executor too: a refutation by a probe the version in force no longer carries is not a
  standing verdict under the current criteria, and revising his own procedure was his named lift, which
  lifted nothing while the run stayed. The move is not silent — `claim_drift` and the closure record name
  a criterion whose procedure changed after it was refuted; at a self-issued root that record is the
  whole safeguard. Kept, the withdrawn command also failed
  the node on every later round and the accepted challenge came back in a loop. The validator's own
  findings stay.
- **A regression probe is shown runnable, and matched however it is re-run.** A probe the validator found
  that once refuted a node must be re-run before that criterion passes; a pinned probe's run is not one of
  them — the pinned probe is demanded every round as itself, and its run under a second id was a demand no
  report could meet. It was shown to the next validator as stored: a
  multi-line program collapsed onto one line, over a probe-inputs directory that is laid down fresh every
  round — a command that could not run as shown, so the validator ran its own version, nothing matched, and
  one pass was refused three times. The command is now stored as run, with the round's inputs directories
  named rather than spelled, shown over this round's directories, and matched by its id or by the command
  the validator ran over them. The executor's rework packet shows each refuting probe as it was run. A
  finding over the inputs of a probe the contract no longer pins is shown, not demanded.
- **A criterion's withdrawn pinned probe takes only that criterion's findings with it.** Another
  criterion's finding by the same command stays in the regression set.
- **Two probes of one criterion on one command are refused at admission.** A probe is named by its
  command, so the second was laid down over the first and never run while the record said it was. The
  plan's authoring asks for such a pair to be repaired before the build; a pair still standing after the
  repair rounds ends the call with the refusal that names it.
- **The plan's author holds criteria to the goal's own quantifier and does not pose checks as work.**
  A criterion is never narrower than the goal's clause: an input the goal describes, at any size the
  environment holds, is decided in a criterion with probes at that range's boundary — never moved into
  ACCEPTED_RISKS, which holds only events the goal does not describe. A subtask whose only work is to re-run
  its siblings' checks is ballast (a checking artifact the goal names is still work); a criterion over two
  independent subtasks' joint behaviour goes to the parent rather than ordering them; a probe program is
  pinned as an input file of its own instead of being inlined in quoted shell. Measured on json_parser: a
  plan that filed deep invalid nesting as an accepted risk, against a contract that asks for ValueError on
  any invalid input, carried the defect through both modes' closed trees.
- **The log carries the contract a dispute installs.** An accepted CHALLENGE puts a new version of the
  contract in force, and until now only an ASSIGN's version was written to the log: what a dispute
  replaced could not be read back, and the readers of "the version in force at a delivery" went on
  reading the one before it. `claim_drift` now counts an accepted challenge as a version, with the
  challenge's reason on it, so its `narrowed` and `reworded_after_refutation` read differently on
  logs written before and after this change.
- **The validator's retry no longer escalates to a larger model by default.** A report that came back
  without a verdict is retried on the node's own tier; `GFSO_VALIDATOR_RETRY_MODEL` names a tier for an
  installation that wants the escalation. The escalation also stuck: once a node refused one report, every
  later delivery of it was validated on the larger model — 13 of 19 validations on a small automatic run.
  It priced over the cause of the refusal rather than removing it, and the doors no longer advise it.

- **Every delivery is observed, whoever holds the node; the issuer decides.** The instrument now observes every
  delivery by default, internal nodes included (`GFSO_VALIDATE_INTERNAL=0` narrows it to the seams) — §14.5
  decides who signs an internal node, not whether anyone looks at it. SOLO used to observe nothing below its
  root: the protocol text called a validator on an internal node "pure overhead" and an internal node closed
  on its executor's own self-check. Now every mode needs a validator (`set_mode` says so); under a mode a PASS
  stands on an APPOINTED observer's record of that delivery — the instrument, or the node's issuer where he
  is not its executor — never on the executor's self-check or a hand record by anyone else, and the refusal is
  lifted by the issuer's own move, `validate_result`. Under SOLO and SEMI, where the user's agent is a node's
  issuer, the instrument observes and records and the agent signs; under AUTO the system signs. A divergence
  an appointed observer recorded is that criterion's value: no later record turns it into a pass (Inv-2) —
  a hand PASS no longer overrules an instrument's FAIL — and every record of a delivery is kept, so a later
  record cannot launder an earlier refutation away. Where the observer's own pinned probe is wrong, a revision
  of the criterion's procedure is admitted through the same plan re-check an edited criterion gets. With no
  mode set, a project with a validator registered is now observed at every node too; its seams keep the older
  rule (a current PASS on the record).

- **Modes: the user chooses who holds the work.** `set_mode(solo | semi | auto)` on every door records the
  choice on the project (numbered and stamped). SOLO: the user's agent holds every node. SEMI: it holds
  the top of the tree (by default the root; `boundary=k` holds depths 0…k−1) and registered executors of
  the project hold the rest. AUTO: the system holds every node, the root included, and the user's agent
  is the goal's customer — the root's issuer — who states the goal and reads its status. Under a mode a
  node's Del comes from the mode at issue (each system node's executor differs from its parent's, so
  every one is a seam), and the doors refuse any move the mode gave to the system, whatever name the
  call is signed with. With no mode set nothing changes. The mode is chosen before the plan, so
  `set_mode` on a name the server does not have yet creates that project, on the HTTP and CLI doors as
  `use_project` does on MCP.
- **The root's issuer is the goal's issuer.** A root created under a mode records who created it;
  `issuer_of(root)` answers that party, so a root handed to a system executor is not its own issuer.
- **The machine issuer** (`gfso.issuer`): where the issuer of a node is a machine, the system makes the
  issuer's moves — the plan gate's findings, disputes, escalations, a refuted decomposition, a parked
  executor, an external block — from one context assembled from the graph (the goal, why the node
  exists, its contract, what happened to it, the open question), and only by moves the protocol gives
  the issuer in that state, checked before anything is signalled. Under AUTO the root's criteria are
  append-only for the system; every loop it can enter is bounded, and a node it cannot bring to a
  verdict is closed by its issuer rather than left waiting.
- **The machine issuer can reshape a split** (`drop_child`): an unsettled child is cancelled, the split then
  covers around it — the re-decomposition §14.2 names. Before, its moves only added to a child, so children
  that needed each other (a Dep cycle closed by a BLOCK) left it restating a child it may not narrow. A child
  it adds names the siblings whose results its checks read (`reads`), each a Dep (Ch. 10), so it runs after
  them instead of blocking on them; a child it revises can take on this node's criteria it carries (`covers`),
  so a criterion the issuer adds is mapped rather than left a hole it can only restate around. Its answers
  keep to the language of the user's own opening sentence, whatever else the packet carries.
- **A system executor consents to its own contract.** A decomposed node held by a registered executor
  is asked ACCEPT or CHALLENGE by a round of its own; a cancelled one is confirmed by its executor.

- **CHECK-6 routes to no failure mode**, as §13.4 now states it: a leaf with no executor is one that was
  never issued, so what the check guards is Del's own definition, not a mode. `/api/check_map` carries it
  with an empty list and the page groups it apart from the checks outside the battery.
- **The registered role that validates a delivery is called the validator everywhere** — in the code, the
  prompts the product sends, the API's fields (`will_be_validated_by`, `validated_by`, …) and the tests.
- **The product's own agents run without the operator's personal configuration** (`--safe-mode`: no
  CLAUDE.md, skills, plugins, hooks or MCP servers), in every mode — nor the operator's configured
  answer language, which that flag keeps: an issuer on an English goal had written its reasons into the
  graph in the operator's language.
- **A verdict recorded without a reviewer's name is recorded as the caller**, so an executor cannot
  validate its own delivery by leaving its name out.
- **An authoring round that returns no criteria leaves the root's contract standing** instead of
  re-authoring it to an empty one, over which V is vacuously true.

- **A lapse hands the node to its issuer at once, and a rejected dispute returns to the wait it
  interrupted.** `OVERDUE` is gone: the first timeout of `OFFERED`, `CHALLENGED`, `EXECUTING` or
  `REWORKING` goes straight to `ESCALATED`, and re-ASSIGN is admitted in every live state but `IDLE`
  and `CANCELLING`. A node a database holds in `OVERDUE` is moved to `ESCALATED` when the database
  opens, logged as a migration rather than a signal; audit rows naming it read as `ESCALATED`.
  `REJECT_CHALLENGE` returns to `OFFERED` when no `ACCEPT` of the current packet version stands in
  the log, and to `EXECUTING` otherwise — packet, deadline and rework count unchanged — so a
  challenge raised from the offer no longer puts the executor to work on terms he never accepted.
  The table is held by four property tests (entry-exclusivity, owner-only moves, no work without
  consent, what a timeout may do), each with a one-cell mutation control.
- **The engine follows canon v4.1: the clock never issues a verdict, and the dispute stays open
  after consent.** `VALIDATING` no longer closes `DONE(auto_pass)` when the issuer does not validate in
  time — the one timeout that invented an acceptance, and one a parent's executor could obtain over
  his own child by letting its validation lapse. It is bounded by `T_validate` alone, counted from
  the delivery, and it routes to `ESCALATED`: the delivery stays in the log, the issuer is asked
  again, and his silence closes the node without ever passing it (§24.7). `AUTO_PASS` remains a
  readable value for rows written before this change; nothing produces it.
  - Every non-terminal state now carries the bound §14.2 gives it — the packet deadline in the work
    states, the deadline and the state's own bound in the answer states, `T_validate` in
    `VALIDATING`, their own bound in the protocol states — and the bounds are ON by default
    (`GFSO_BOUND_<STATE>` overrides each). A bound that can be switched off is not a bound.
  - Every entry into `OFFERED` carries a live deadline: the engine writes a default inside the
    parent's own deadline when the issuer typed none, and marks it as supplied so no check reads the
    engine's default as the issuer's ordering claim.
  - A timeout names the visit it bounds and does not act on a state entered after it; a bound
    already passed fires on entry, so a state entered after its time admits no signal before its own
    timeout.
  - `CHALLENGE` is admitted after consent, from `EXECUTING` and `REWORKING`: the spec defects the
    a-priori battery cannot see are met in the work, and routed through `BLOCK` the dispute lost the
    two closures that answer it. `REJECT_CHALLENGE` returns the node to work under the same packet
    version with the rework count as it was; every new packet version resets that budget, which is
    the issuer's forecast for one contract.
  - A criterion that pins no procedure is refused where the **packet** lands — the first ASSIGN, a
    revision, a split's children and the contract an accepted dispute installs — and not at the
    executor's `ACCEPT`: a refusal must be liftable by the refused party's own moves, and the
    executor cannot author the contract he was handed.
  - The rework budget starts over when a packet FIELD moves, and not on a re-presentation of the
    same contract: resetting on any re-ASSIGN made `max_iterations` evadable without end.
  - A child is not issued — first `ASSIGN`, or `REOPEN` — under a parent that is unissued, settling
    or settled; a re-decomposition that drops an issued child cancels it, with its subtree; the
    cascade reaches every live descendant, including those under a child that has already settled.
  - A pinned probe carries the files it reads (`inputs`), written by the system at validation time into
    a directory the validator owns — at the machine door and, through `probe_inputs(task_id)`, at
    the by-hand one. Measured on `c_compiler`: two central probes iterated over test corpora the
    executor wrote, which grew from 60 and 36 files to 79 under a node that closed with
    `procedure_moved_since_authoring: false` — a fixed command whose object moved while its digest
    did not. The corpus is part of the procedure's digest and of the criterion's version, so a
    swapped corpus is visible to `claim_drift`; an input path that would land outside its probe's
    own directory is refused at ASSIGN rather than dropped at validation time; and a command that
    iterates over a set the contract does not pin is NAMED on the node — it is not refused, because
    whether a probe can see a divergence is FM-3, which no structural check guards. The closure
    record carries the same fact (`probes_over_unpinned_sets`), so a verdict can be weighed for it
    after the fact.
  - In a delegated graph the issuer's own moves are made: a dispute is answered with a corrected
    contract (re-consented) or a rejection with its reason, instead of waiting out its bound — and
    an adjudication that would DROP a criterion is refused, because a dispute is not a licence to
    narrow the goal.

- **`ESCALATED` is no longer a terminal state, and a project has exactly one root.** The two are one
  defect in two places: the protocol did not guarantee that the obligation to act always has an
  OWNER. Inv-6 asks that the admissible signal set be *defined* in every state, and that was met by
  defining it empty — which is right only where the work is over (DONE, ABANDONED). `ESCALATED`
  means the executor stopped and the issuer must decide, and it admitted no act of the issuer:
  `revise` refused it, it was absent from the reassignable states, and the engine said in as many
  words that its resolution was "outside the FSM". A state whose meaning is "someone must decide"
  that names neither the someone nor the decisions leaves the next move to whatever sits outside the
  protocol. Measured cost, on a `c_compiler` run: the root escalated, the agent built a second root
  beside it, then a third, and closed the whole goal on a childless leaf while the work hung under
  the dead one.
  - `ESCALATED` is now the ISSUER's waiting state, the mirror under Inv-4 of `OFFERED` where the
    EXECUTOR owes the answer. It admits his three moves: a re-ASSIGN → `OFFERED` (raising the rework
    bound and changing or narrowing the criteria are both packet fields, so Inv-1 makes them one
    act, and from this state the re-ASSIGN may carry no spec at all); the universal `CANCEL`, which
    closes it and cascades the live subtree the escalation never touched; and its own timeout, which
    settles it — through `CANCELLING`, because escalation cascades nothing and the node's children
    are still live under their own contracts, so silence takes the cancellation's own path and the
    subtree goes with it. The issuer's silence closes a task; it never drifts toward a pass. His
    window is the state's own grace, held apart from the opt-in per-state age clock for the reason
    `CANCELLING`'s grace already is: the other exits belong to a party who may never answer.
  - A parentless node is not a free-standing task, it is THE goal: `V(root)` is the project's
    verdict, and the canon's one composition rule needs a parent, so a second root is a second
    verdict with no rule combining them. Creating one is refused, and the refusal names the two acts
    that were meant — give the node a parent, or open another project.
  - The guarantee, not just the two repairs: `tests/test_the_obligation_to_act_always_has_an_owner.py`
    enumerates every state and holds that a state where the work is not over admits at least one
    signal, and that the door names the owner and the acts. The enumeration is over STATES and every
    remaining hole was found at a DOOR, by somebody driving the product — so the file also pins those:
    that `revise(id, max_iterations=…)` exists (it was named by the escalation directive and did not
    exist on any door), that the frontier asks an escalated PARENT for a decision rather than for a
    plan check it cannot take, that a settled goal is not reported as a structural block while
    `reopen` goes unnamed, and that the silence has a bottom on a default install.
  - Carried into `gfso/decompose/`, which was the layer an agent actually drives: `auto_decompose`
    refused an escalated root as "terminal … a completed goal is frozen; start a NEW goal (new root)"
    — the literal instruction the measured run followed, twice — and a refine fold froze an escalated
    child. Narrowing the criteria of an escalated node is the issuer's second move, so it is now what
    that door does.
  - Two states whose meaning is "a decision is owed" now say whose and what: `ESCALATED` names the
    issuer's three moves wherever a reader meets it (the frontier, the action surface, the page, the
    decomposition verbs), route-aware — only the exhausted-loop route offers the bound, the clock
    routes offer the deadline — and `OVERDUE`, one tick earlier, says the clock is about to hand the
    node over rather than answering "no actionable node … check `list_holes`" over a childless leaf.
    A settled goal likewise reports itself as settled and names `reopen` with the budget left,
    instead of calling itself a structural block.
  - Canon §14.3-bis derives it; §26.9(b) is corrected with it — `ESCALATED` moves from the free
    timeout-geometry decorations to the tier forced by IC, where `CANCELLING` already sits, and the
    forced backbone is ten states rather than nine. `Fsm.lean`, `FsmCanon.lean` and the TLA table
    move with the code; Inv-5's deadline path is now three timeouts instead of two, because it ends
    in a handover before it ends in a settlement.

- `docs/EVIDENCE_LOG.md` §13.10's bill figures now read: validation is **0.710** of a closed run's
  spend and the run costs **$10.40**. They were wrong, and in both directions before they were
  right: a run's model calls are recorded in two places, whether those two overlap depends on which
  regime spawned the executor, and neither file says so where they are read. §13.10 states that
  difference where the numbers stand. §13.8's own share figures are unchanged; its label is
  sharpened to say they cover validation of the delivery rather than all validation. The account of
  how the figures were arrived at is process and lives outside the public record.

### Fixed

- **An accepted dispute can correct an automatic root's pinned probe.** The text of an automatic root's criteria is
  the user's and is kept exactly; a machine issuer that accepts a dispute may re-pin the check of the criteria the
  dispute questioned — named by the challenge, or cited by the failure it answers — never with fewer probes, and the
  move shows in the claim's drift. Before, a corrected probe under the same criterion was dropped as "no change", and a
  root whose probe its own criterion's text refuted was closed by its count of unproductive answers.
- **A session that names no project is told which projects exist.** Where its fallback is `default` and the server
  holds other projects, an MCP call with no `project` and no `use_project` is answered with their names instead of
  being answered from `default`, where a goal stated by mistake is planned and never executed.
- **A validator's failed list shorter than its failing entries is read off the entries.** A FAIL report whose
  `failed_criteria` omits some of its own non-pass entries is recorded with those entries' criteria; before, the whole
  report was refused and the nodes it covered were left with no verdict until the clock escalated them. A list naming a
  criterion its entries pass is still refused.
- **A machine issuer's move finds the child it names.** A child is found by its stored id, or by the name the issuer
  gave it when it added it, a live child first — in the child it revises or drops and in the siblings a new child
  reads; before, a child the issuer had just added, or a sibling named without its parent, was "not a child" of its
  parent.
- **A model call is ended at its cap even when the child goes silent.** The cap was checked only as a line of
  the stream arrived, so a child that stopped writing held the call past its cap until the node's own state
  bound ended the wait around it (a root validation stood 340 minutes with no answer across a sleep of the
  machine). A timer now ends the process tree at the cap.

- **The machine issuer can clear a register entry that names the node's own criterion.** CHECK-4 refuses such an
  entry (a unilateral amendment of the contract, not a risk), and no plan move reached the node's own register:
  an automatic run answered `revise_child` eighteen times over that hole at its root and stopped with the whole
  tree offered. The plan episode now shows the node's own ACCEPTED_RISKS and has `drop_risk`, which removes
  exactly the flagged entries — it cannot add one (that would narrow the goal at the plan gate) or empty the
  register.

- **A pinned probe is read by its hash inside its own criterion.** A validator that ran every pinned probe of
  a node and cited them as `568a2aaa` was refused as "the procedure was not run" and paid again on the retry
  tier; the pinned check, the regression check and the coverage count now read one way — a bare hash under
  the criterion it is reported with, the full `criterion#hash`, or the command itself.
- **An agent run loads only the tools it may use.** The approval list alone loaded every built-in tool, so a
  read-only validator held Write, Edit and PowerShell and re-read ~30 tool schemas on every call; runs now
  pass `--tools` with the same names.
- **A register entry never decides how a criterion's behaviour comes out.** The plan author filed "lone
  surrogates are accepted rather than rejected" as an accepted risk; the decomposer, the plan checker, the
  validator and the executor are now told that ACCEPTED_RISKS holds uncertain events only (§13.1) — a behaviour
  on an input the goal describes is decided in a criterion, and changing what a criterion demands is a
  revision of the criteria.
- **A delegated executor sent back to rework is told why.** Its packet named the failed criteria and nothing
  else, so it re-ran its own checks, found them green and re-delivered the unchanged work round after round.
  It now carries, per failed criterion, what the validator observed and the probes that refuted it — the
  same findings the human door's directive already read.
- **A dependency a BLOCK discovers enters the plan only when its issuer confirms it** (§14.2, §15.2). The
  plan's checks, the execution order, consumption and the dispatcher read E_Dep — the declared edges and the
  confirmed discoveries; a confirmed discovery that would close a cycle is not adopted. Every record still
  counts in q_Dep. CHECK-2 used to run over the provisional record as well, so a BLOCK naming a sibling that
  already waited on the blocked node turned the plan red and stopped every sibling. Such a record now tells
  the blocked node's issuer that what it names cannot come first — in the BLOCK's reply, the BLOCKED
  directive and, under AUTO, the machine issuer's question on that node, whose answer refutes it; once a
  block of the same contract has been answered, such a block — and a confirmed discovery against the
  plan's order — is the split's repair. The waits read are E_Dep, the blocks
  that stand and a parent's wait on its children, each while its producer is unfinished — so two blocks
  naming each other, or a block naming its own ancestor, is asked as well. A record whose block no longer
  stands (the node was re-issued, cancelled, or its bound fired) is closed unanswered: counted, and never
  again read as the reason for a later block.
- **A block clears itself by one rule.** The dispatcher confirms a block once its producers pass, and the
  machine issuer asks about the others: a block naming nothing still to be produced, a repeat block on
  producers that had already passed (it was confirmed again and again, a paid executor run each time), or
  one whose producers wait on it.
- **The machine issuer's closing count no longer counts the checker's disagreement.** A review of a changed
  plan that raised again only findings already answered by a dispute counted as a review that moved nothing,
  so a few re-issued children could close a converging root.
- **"Touched since the FAIL" is read off the log's order, not the clock.** The rework gate and the
  dispatcher's automatic block resolution compared state timestamps; on a coarse clock tick a child that
  passed after its parent's FAIL read as untouched, and the parent's repaired re-delivery was refused.
- **Under AUTO the system validates the deliveries of the work the mode handed it.** The dispatcher's
  validation went through the doors' mode lock and was refused as a customer's move, so no node could
  pass. Where the system is a node's issuer, two validations with no verdict no longer park the node for
  an issuer told to decide; the validator is asked again until VALIDATING's own bound hands it on.
- **A mode changes on the user's word.** Refusals no longer offer `set_mode` as the agent's way out; once a
  project has work in it, `set_mode` takes `user_said` — the user's own words, recorded with the mode.
- **In semi-auto the holder does not take or hand in a node it holds with no split**: the mode means the
  system executes below the plan, and one person's work is the solo mode. A node it holds with a split is
  handed in only when its PASS could follow — every active child passed and no criterion left without a
  child to carry it — so the holder cannot deliver its own work and cancel or extend the split under it.
  What no structural rule sees is who wrote the files; the root is still validated independently at its
  seam. The engine enforces it on the node, whatever
  door the signal comes through, and the next step and `available_actions` ask the same rule; work first
  consented to before the mode was chosen is kept without a split; the decomposition verb accepts a root
  only after its split, and an issued node is split by its own contract with the caller's request as
  guidance.
- **A plan is admitted only on a Level-2 verdict about that plan.** A review round the checker ran and
  read nothing replaces the last record instead of leaving it to be read as current, and a contract
  installed by an accepted dispute stales the verdicts over it, as a revision does. The record keeps the
  plan's verdict and the goal's reading apart: a round that did not read the goal carries the obligations
  already named, a goal reading that failed is no reading, and a round with no verdict is no baseline for
  progress. A dispute needs a verdict that stands.
- **Refusals under a mode name the caller's own way on** (leave `executor` / `assignee` out; name one of
  the project's executors), not the user's choice of mode.
- **The machine issuer is shown what a plan decision rests on**: each child's whole contract with its
  checks and every open finding with its reason; an absent review is said to be absent. Not carried: the
  source statement a goal points to and files in the workspace.
- **The machine issuer's budgets are bounded without cancelling a converging goal**: a plan episode takes
  at most 24 answers and is never closed on a fix no review has read; disputes do not spend it, and a
  dispute of a finding already disputed is refused; a question whose calls keep failing is retried at a
  doubling interval up to two hours instead of being muted.
- **A regression probe is handed back to be run**, with what was recorded when it refuted, not as an output
  the delivery "must show" — a recorded expectation is sometimes the requirement and sometimes the
  failing output.
- A bare block is not resumed by a producer that was already done when it was raised; a new contract
  version tells its executor which criteria failed on the last one.

- **A stopped or killed server left its executors and validators running and spending.**
  `gfso.adapters.children` gives the server's descendants its lifetime.
  - On Windows, a job object the server puts itself in ends them with it, a hard kill included.
  - On POSIX, each child's process group is killed at `gfso down`, at shutdown and at exit. A SIGKILL
    of the server is not covered there, and the module says so.
  - Every call ends the tree it started.
  - A graceful stop waits five seconds, not for every paid call.
- **A refused validation was retried whole.** A report is refused for a single gap. The next attempt
  on the same delivery now keeps the entries that decide their criterion on their own, under the same
  checks the merged report faces, including each one's own run's tool ledger. It validates only the rest,
  and records which part it reused and who validated it.
- **The drift report called a claim unnarrowed when a refuted criterion had been rewritten.**
  `claim_drift` now answers ⊥ (`narrowed: null`) and names the criterion in
  `reworded_after_refutation`. Every FAIL verdict keeps the version it validated, taken at the last
  DELIVER, and a version includes each probe's `expect`.
- **The rework bound had four spellings and two of them still said 3.** The default moved 3 → 12,
  but `Engine.assign_task` carried its own `if max_iterations is None: 3` — the door
  `create_task` uses and the door `auto_decompose` authors the ROOT through — so the node the raise
  was made for kept the old bound while the change was reported as shipped. One constant now
  (`core.types.DEFAULT_MAX_ITERATIONS`), and the storage DDL carries no default of its own.

- **The two answers everything else is guarded by could be starved out.** The server's verb routes
  are synchronous and some of them run for minutes, so the liveness reads — the session lease and
  the runtime switches — queued behind them on the same worker threads: measured, three-second
  client timeouts against a fourteen-second answer, while a lease expires in twelve. Three things
  unlock at once when it lapses: the shutdown endpoint stops refusing, so the server can be stopped
  with work in flight; the dispatcher stops spawning for the roles whose owner it thinks is gone;
  and a new session reads the slow answer as "something else is on this port" and gets no tools at
  all. Both handlers now answer on the event loop, where a busy pool cannot delay them.
- **The roster was written in place, so a reader could see half of it — and a kill could freeze it
  that way.** Registrations are a json file that readers re-read on every access and hold no lock
  on; a plain rewrite leaves it empty for the length of the write (measured: 31% of concurrent
  reads). A process killed in that window — and the shutdown path exits a third of a second after
  the request — left the file truncated permanently, after which every node reports that its
  executor is not registered and the run stalls with nothing to point at. It is now written beside
  and moved over, and where the move itself is refused the registration fails out loud rather than
  quietly.
- **A validation severed mid-flight was recognised by a race.** A contract with more criteria than
  the batch size is validated in concurrent batches that report in completion order, and the question
  "was this call cut?" was asked of whichever answered last. Read as a cut, the call is redialled
  for free; read as an answer that did not parse, it spends the node's one retry and the next one
  parks the node with no verdict ever coming. The question is now asked of the whole validation.
- **A verdict decided differently depending on the case of a letter.** The word a validator
  returns travels as a string and was compared with `== PASS`, so `"pass"` matched neither arm:
  every integrity check fell through as a no-op, the string was stored as it arrived, and nothing
  downstream recognised it — the parent's AND never closed, no signal was ever sent, and the node
  waited in VALIDATING for ever with a verdict on its own record. Per criterion the same field had
  five readers and one of them lowered the case, so `"pass"` skipped the check that a criterion's
  probe was actually run — recording a pass over a probe nobody executed — while `"FAIL"` was
  refused for carrying no reproducible probe, throwing a genuine refutation away and sending the
  work back looking accepted. The schemas declare the enumeration and the reply parser does not
  read it, so this is an ordinary answer from a model, not a malformed one. The word is now coerced
  to the enumeration where every door lands, or refused; the per-criterion field has one reader.
- **A run could wait for something that had already settled, for ever.** A delivered parent one of
  whose children is ESCALATED or ABANDONED can never satisfy the AND over its children (Thm 1), so
  no verdict will arrive — and the frontier answered that with an ordinary wait: `stuck: false`,
  "the graph is working, poll again in a minute". A driver polling that loops until it is stopped
  by hand. The wait is now reported as what it is, with the move that exists named (FAIL the
  delivered node and re-decompose, or REOPEN the settled child while it has reopens left).
- **Three ways for a round to end with nothing signalled, and only one of them was handled.** An
  unreadable executor report got one retry and then an honest park; an exception anywhere in the
  spawn, and a report whose `status` is a word the contract does not define, got neither — the node
  stayed in EXECUTING with its round already spent, so the dispatcher never picked it up again
  while the frontier went on advertising the step. The second of those is reachable from a
  perfectly well-formed answer: an executor reporting that it could not do the work. All three now
  answer to one rule.
- **A delegated executor was started with nowhere to work.** The roster is a json file the
  registry invites people to edit by hand and re-reads on every access, so an entry can reach it
  without passing the registration check, and a directory that existed when a role was registered
  can be gone by the time its node is picked up. Neither was asked: the transport raised into a
  handler that only logged, no signal was sent, and the node was never retried — the run stopped
  with nothing said about why. The question is now asked where the answer still costs nothing, one
  step before ACCEPT fixes the obligation, so the node is genuinely left in OFFERED and its round
  is freed: putting the directory back is enough for the next pass to dispatch it. The place is
  named in the refusal.
- **A role could be registered against a directory that is not there.** The roster refused an
  *empty* `workdir` and read any non-empty string as an answer, so a path naming nothing
  registered cleanly — and a role registered against a place that does not exist is spawned into
  nothing: the executor dies in the transport, and a validator opens an empty tree and FAILs
  correct work over every criterion. The spelling that actually occurs is a POSIX path on
  Windows (`/c/Users/...`), which resolves against the *current drive root* rather than the C:
  drive, so the roster looks right while pointing somewhere else, and whatever runs there writes
  outside the project. The check sits on the registry itself, where both doors pass, and the
  refusal names the path and, when it points somewhere else, where that is. Validator selection
  matches workspaces the same way, so a validator registered under one spelling of a directory is
  still the validator for work registered under another. One exemption, stated because it is a real
  hole and not a detail: a path on a network share is NOT checked, at registration or at dispatch.
  Asking costs seven to twenty-one seconds against a host that does not answer, on a thread holding
  one of the dispatcher's slots, so a slow file server would stall the graph and a momentary outage
  would read as "this role has nowhere to work". Such a workdir is taken as given; it fails where
  it always failed, in the transport.
- **The affordance surface named signals a standing rule would refuse — in three more places.**
  `available_actions` answers "what can be done with this node from where you stand", and the list
  is documented as what would actually be ACCEPTED. It offered PASS on a parent whose children have
  not passed, which Thm 1 (§11.1) forbids outright; it offered PASS on a delivered seam with no
  verdict on the record to anyone on the validator roster, an exemption for *who signs* that the
  engine has never had; and it offered PASS on a node whose own decomposition had since gone red
  (§13.4). The two rules that do not depend on the asker are now asked of the engine
  (`pass_blocked_by`), beside the one the plan gate already had, so the two surfaces that used to
  re-derive them no longer can. Stated exactly: the enforcer is still the validation layer, and
  `pass_blocked_by` is a second spelling that agrees with it — the count of hand-written copies went
  from three to two, not to one. Collapsing the last two needs the owner to live on the graph rather
  than the engine, which the validation layer is the one caller that cannot reach.
- **Every asker was the ISSUER of a root.** The role filter granted the issuer role to anyone at all
  on a node with no parent, while the engine resolves a root's issuer to its own assignee and
  refuses everybody else — so a stranger was shown FAIL and CANCEL, and told in as many words that
  FAIL was open, on a node the engine would not move for them.
- **A refusal's KIND changed on the round trip.** The engine distinguishes three: the state does not
  admit this signal, the transition's own guard said no, and a rule above the machine refused it.
  The classifier read the kind off *whether an error sentence existed*, so a guard refusal coming
  back through the door was relabelled as a rule refusal — the identical refusal answered `guard`
  computed directly and `rule` through `signal`. A refusal for a task that does not exist also came
  back with an empty reason; it now says so, and says to check the project.
- **ASSIGN on a live node had no door.** A re-ASSIGN is a revision and carries a contract, which the
  `signal` verb has no field for — so the signal was listed as available in every reassignable state
  and guard-refused in all of them. It stays listed, because it is genuinely admissible, and the
  surface now names `revise` (and `reassign` for a Del change) as what performs it.
- **An executor that reported it could not do the work had its node moved on as a delivery.** The
  executor's report declares its `status` with an enumeration of three — delivered, blocked,
  challenge — and the reply parser validates the presence of keys, never their types or their
  enumerations, so the declaration was a comment. Six of the package's seven such declarations fail
  closed when a model answers outside them; this one failed open, because the dispatch read
  everything that was neither a challenge nor a block as a delivery. A node whose executor
  disclaimed its own work went to validation, where an independent validator is then paid to assess an
  artifact its author said does not exist. A word the contract does not define decides nothing: no
  signal is sent, the node stays where it is, and the issuer is told which word arrived.
- **An INTERNAL node closed DONE/PASS on a signature with no verdict of any kind behind it.** §14.5
  makes such a node self-verify and §11.2 makes ⊥ not a pass, and the engine held both — but only
  against the node's own executor, because the guard was written against the SIGNER rather than
  against the record. On an internal node the role rules admit one other party, a registered
  validator, and that party walked past it; the seam rule does not apply to an internal node, so
  nothing was left. A child delivered with nothing done reached DONE with `verdict record: None`,
  and its DONE is a conjunct of its parent's conjunction, so it did not stay put. The guard now asks
  for the record whoever signs — the rule the seam already carries: a roster id is a claim about who
  signs, the record is the evidence that validation happened. The affordance surface asks the same way:
  it had its own copy of the old condition and went on offering the PASS the engine had begun to
  refuse. Both legitimate paths are unchanged: a
  DELIVER carrying `self_validation`, and a validator that records before it signs.
- **A refinement round emptied the root's risk register, and that turned its own check green.** The
  contract a refine writes was built by hand and omitted `risk_components` — the fourth positional
  field of a Spec — so every refine defaulted it to none. CHECK-5 (STD-3) quantifies over exactly
  that tuple: a root with two uncovered components reads red before the refine and green after it,
  with nothing covered and no child added. The construction now has a name, so what the decomposer
  does not author is carried rather than dropped by omission.
- **On a node with no executor, the surface said there was no move and the engine moved it.** Both
  role rules are guarded as "if there is a holder and you are not them", so an unassigned node
  accepts issuer and executor signals from anybody; the affordance surface matched on neither half,
  then on one. A caller who is told they have no action gets no refusal to lead them back, which
  makes this the worse direction of the same defect.
- **When several gates applied to one node, the caller got whichever fired last.** The reason was a
  single slot each gate overwrote. All the reasons are now returned, with the ones that removed a
  signal first and the ones that only explain a signal still on offer after.
- **`gfso up` exited non-zero in silence.** Every branch of the reconciler composes a sentence — left
  alone because another session is connected, because work is in flight, because the server refused
  to stop, because reporting was asked for instead — and four of the five returned without it, so
  the exit code was the whole of what a caller could read. Every outcome now carries its reason in
  what it RETURNS, so a caller that is not a terminal can read it too, and every outcome is narrated
  exactly once — by the verb that makes the decision, the door owning only the exit code.

- **A PASS could be recorded, and a node closed, with no observation of any criterion.** Two guards
  were vacuous at once: the floor that asks for one observation per criterion computed its
  requirement over the criteria that are not dependency links, so a contract left holding only an
  engine-authored `dep__*` criterion asked for nothing; and the engine's report battery ran under
  `if per_criterion is not None`, which an empty observation set switched OFF rather than failed.
  A FAIL is unchanged — Inv-3 asks it for the failed set, not for a line per conjunct.
- **A child that reached DONE on the timeout locked its whole ancestry.** The canon makes auto_pass
  an acceptance (§12.2, §14.3), and the parent's conjunction was reading "DONE with a verdict
  somebody gave", so the child was terminal, consumed, and un-reopenable while the frontier reported
  the graph as working. Composition and readiness now read acceptance; the metrics still exclude
  auto_pass (§15.2), and every surface names the nodes a result stands on that nobody checked.
- **Two of the three surfaces answering "may the children start?" could say yes over ⊥.**
  `get_review` wrote `verified and not open_findings`, and an unreadable Level-2 verdict is `None`,
  which is falsy — so the reading doors admitted execution while the engine refused the child in the
  same second. One owner now, on the engine, where the refusal is decided.
- **CHECK-7 read a child bound's number and dropped its operator**, so two children bounded `<= 100`
  entailed a parent bounded `< 200` — a positive verdict on the Semantic level for an entailment
  that does not hold, in the exact arithmetic §13.4 annotates. CHECK-8 had the mirror defect and
  reported `x <= 5` with `x >= 5` as a contradiction.
- **A structured reply was matched by required keys, and the two patch schemas require none** —
  so any JSON object in the reply, including an echo of the schema itself, could be taken as the
  answer. In a refinement round that surfaced as "empty fold — converged" over a round that had
  answered nothing.
- **A validation call cut mid-flight was charged against the node's one retry** and escalated to a
  costlier tier, which repairs a thin report and not a severed pipe. The provider now reports a
  stream that ended without its result event, and a cut call gets its own small, finite budget.
- **The two doors sent a validator to different working directories** for the same node: the
  dispatcher asked the graph first, the manual verb asked the roster first. One owner; the graph
  answers first because where the work is is a fact about the graph, and the roster still answers
  when the graph cannot.
- **A revision could not move the deadline** — a packet field Inv-1 names, and §14.6 walks — leaving
  CANCEL, which cascades, as the only way to reschedule. `revise` now carries it; omitting it keeps
  the node's own.
- **Questions scoped to a subtree were answered by an id-prefix convention** rather than by the
  parent edges, so a graph whose nodes are not named `root.child` fell out of every scoped answer.
- Internal `claude -p` calls no longer inherit the operator's hooks, for the reason they already do
  not inherit the operator's MCP servers: a hook written for an interactive console injects its own
  instructions into an internal call, and on the Stop event can refuse the call's exit.

## [0.1.0] — 2026-09-06

The first published version. Nothing before this was published — there was no 0.1 and no 0.2 to install — so the public line
starts here, at the number that says so rather than at one implying a history that does not exist.
Earlier work lives in the git log.

`0.x` is a statement, not a placeholder: the protocol and the state machine are stable because they
are the canon's and the canon is closed, while the Python API, the CLI surface and the UI may still
change under a minor bump. The release policy, and the procedure that enforces it, are the
comments at the top of `.github/workflows/release.yml`.

### Added

- **Protocol engine.** The 12-signal / 12-state FSM of canon Chapter 14, with the transition table as
  the single source of truth for behaviour, over a task graph with criteria, coverage mappings,
  dependencies, deadlines and an accepted-risks register.
- **Verifier ≠ executor gate.** A `PASS` signed by a node's own executor is rejected at every
  delegation seam — and at the root — until an independent verdict for the current delivery is on
  record (§14.5). `record_verdict` is the human counterpart; `validate_result` spawns a read-only
  validator that runs the criteria.
- **A green that is not green does not stay quiet.** A node can stand at `PASS` while its own current
  record says `FAIL` — the signature landed, and the instrument's verdict arrived seconds later at a
  node the state machine had already closed. The engine had always detected this (it is `q_V`'s
  numerator) and only a metric said so. Now `next_steps` refuses to answer *complete* over such a
  node and names it under `refuted_passes`, `gfso status` renders it as `[X] … PASS CONTRADICTED by
  its own current verdict` rather than the tick an earned node gets, and `get_verdict` carries
  `contradicts_state`. A verdict that lands after a node closed is kept beside the one it closed on
  (`closed_on`) instead of replacing it: a later record is evidence about the same delivery, never a
  replacement for the one that was acted on.
- **A verdict says which of three kinds of party produced it.** Asserted by hand, self-reported by the
  node's own executor (§14.5 D6), or produced by a registered instrument that is not the executor —
  three different weights of evidence, where the read used to collapse the middle into the last. The
  dispatcher will not replay a hand-asserted verdict under an instrument's name.
- **An observation has to observe, and a dispute has to give a reason.** A `PASS` whose per-criterion
  text only restates the verdict (`"ok"`, `"looks green"`) is refused the way a `PASS` with no text
  already was — over an empty conjunction of criteria too, where the rule was otherwise vacuously
  satisfied — and a Level-2 finding cannot be discharged by `"nah"`. `get_review` now says which
  findings were closed by argument rather than by changing the plan. The floor is on ASSERTION, not
  on evidence: it cannot refuse a sentence that names a command nobody ran, and it says so.
- **Every metric arrives with what it means.** `/api/metrics` and the `metrics` verb serve `means`
  from the module that computes the formulas, so a number and its explanation cannot drift apart, and
  they carry `false_fail_share` — the diagnostic the canon says to read beside a low `q_D`, which the
  door had documented and silently dropped. `⊥` renders as a dash, never as a score of zero.
- **Replacing a node's criteria says what coverage that destroyed**, and whether the loss is final —
  a mapping to a child that has already finished cannot be re-made, because adding a coverage to a
  terminal contract is a revision of it.
- **The bridge survives a server restart under it.** The client's side of the stdio bridge is opened
  once and outlives every rebuild of the HTTP leg; a call in flight when the leg breaks is answered
  rather than left waiting, including the one whose failure discovered the break. Before this, the
  first call after a restart sat silent until the client's own idle ceiling — thirty minutes — while
  the server was up and serving others.
- **Level-2 review of a decomposition (§13.4).** `review_decomposition` checks, per parent criterion,
  whether the mapped children's criteria causally carry it, and the engine will not let a child begin
  executing until the parent's review is current and its findings are dispositioned —
  by a plan edit or by a written `dispute_finding`.
- **`auto_decompose`.** One decomposition verb, dispatched by the target's state: it authors a
  verified subtree from a request, or runs refine rounds over an existing one, folding new findings in
  as a revision that preserves ids, owners and accepted risks.
- **Delegation by assignment.** Register executor and validator roles once; a node assigned to a
  registered executor is dispatched, its report wrapped into canonical signals, its delivery
  auto-validated, and a failed criterion re-entered into a bounded rework loop. People are never
  registered — a node assigned to a person waits for their signals.
- **Three doors over one engine**, generated from a single tool registry: HTTP+WS API, CLI
  (`gfso run <tool>`), and an MCP surface for agent sessions. The web UI is a client of that API,
  not a fourth door — which is why every write, whichever door made it, appears in it live.
- **One shared server.** `gfso up` reconciles the single server at `127.0.0.1:8000` against the
  working tree — starting it, restarting it when it serves stale code or the wrong switches, and doing
  nothing when it is already correct. Projects, not ports, are the isolation boundary.
- **Embeddable pure core.** The zero-dependency `gfso-core` distribution, built from a manifest whose
  closure is proven on every test run, with a pre-registered acceptance suite for embedding it into a
  foreign host (`docs/embeddability_acceptance.md`).
- **Guards in CI.** Four of them: three check that the citations, names and counts in this
  repository's prose and code still match the canon, and the fourth is the fail-closed Lean axiom
  whitelist. The Lean development is built in CI too. The three TLA+ models are model-checked by
  hand and their runs are recorded in `formal/tla/README.md` — TLC is not a CI step, and the state
  spaces it produced are not in the repository.
- **Installed from PyPI, and usable from anywhere.** `pipx install gfso` carries the engine, the UI,
  the agent door and the examples; `gfso setup` registers the door with Claude Code, brings the one
  server up and reports; `gfso doctor` states what this installation is and what blocks it —
  version, state home, who holds the address, whether the Claude Code CLI answers; `gfso --version`
  reads the single place the version is written; `gfso demo <name>` runs a shipped example.
- **One state home per user.** An installed package keeps the database, the log and the agent
  registry in `~/.gfso` (a source checkout keeps them in the tree), and `GFSO_HOME` overrides it on
  **every** door — including `gfso connect`, the one an agent client runs, which honoured only the
  caller's working directory. Separate pieces of work are separate projects in the one home.
- **The distribution itself is tested**, not the field that describes it: the wheel and the sdist are
  built, opened, and the wheel installed into a fresh environment and driven from a directory that is
  not the repository. Both directions are checked — every runtime asset arrives, and no internal
  document leaves.
- **A scope boundary can be declared through the agent's door.** `scope` was written back but never
  read on input, so the only place left for a capability the goal excludes was the risk register —
  which refuses it, correctly, for having no materialization probability (§13.1).
- **This documentation surface**: `README.md`, `docs/USING_GFSO.md`, `docs/TASK_PACKET.md`, `docs/architecture.md`,
  `gfso/examples/`, `SECURITY.md`, and this file.

- **A closed node says HOW it closed, on every surface that draws it.** One record answers who
  produced the standing verdict — an instrument, the node's own executor, or a person who named
  themselves — whether a hand verdict displaced an instrument's opposite one, and whether the node
  stands at `PASS` over its own current `FAIL`. It rides on the node reads and on the graph the UI
  draws, so a contested closure is ringed, a hand-asserted one is dotted, and the header counts them
  apart from the plain tally of finished nodes. `gfso status` reads the same field, so the marks no
  longer disappear while a project still has work in it.
- **A check answers four words, not two.** `met`, `unmet`, `skipped` — and `met_vacuously` for a
  check whose subject set is empty: deadline coherence on a plan with no dependency edges is true,
  and true of nothing. The page draws it `∅`.
- **A wholesale contract replacement can refuse to land on a contract that moved.** `revise` and
  `edit_criteria` take `expect_criteria` — the criterion names the caller read — and refuse, naming
  what was added or removed since, instead of silently dropping a concurrent author's work.
- **A self-reported `PASS` has to say what it checked.** A `DELIVER` carrying `self_validation=PASS`
  over a report that records nothing does not become the record an internal node is validated on
  (§14.5 D6): the floor is the one already applied to a reviewer's observations, in one place that
  both doors read. Reporting your own failure is never gated.
- **The plan gate stops re-litigating what a stronger plan already settled.** A criterion ruled
  sufficient carries forward when its own text is unchanged and the children covering it have only
  GAINED criteria — a conjunction that entailed the parent still entails it with a conjunct added
  (§13.4 CHECK-7). Rewording or removing one re-derives it, as it must.
- **An unobserved conjunct still cannot carry a `PASS` — but a paraphrase is not an unobserved
  conjunct.** The link between a named behaviour and the probe that observed it is matched against
  the shorter of the two descriptions, so a probe that ran and reported under different words is no
  longer thrown away, and a demotion names the labels it compared.
- **The project you chose survives a restart.** The switch is remembered, so a new server process
  starts where the last one was pointed instead of moving every reconnecting session to `default`.
  An explicit `GFSO_PROJECT` still wins.
- **The web UI is a door, not a picture.** A node is linkable (`?task=<id>`); the identity the page
  signs with survives a reload; one edit sends one revision; the Level-2 findings that block a graph
  are rendered where the review is read, instead of a green tick counted from the wrong fields; the
  control that repairs a plan is offered wherever the engine admits a revision; the graph is
  refreshed one call at a time, so a live update cannot leave it half-drawn; and the canvas is
  framed and resized around the detail panel.

### Changed

- **The vocabulary is the canon's, from the enum to the model checker.** `OFFERED`, `REWORKING`,
  `ABANDONED`, `OVERDUE`, `CONFIRM_CANCEL`, `ACCEPTED_RISKS`, `AUTO_PASS` and the rest now spell in
  code what v4.0 spells in prose — one vocabulary, written and read. The value-level shim that
  decoded the previous spellings on the way in is gone with the migration that needed it. (The one
  read-map that remains is older and unrelated: a pre-v3.7 database stored cancellation as
  `DONE(reason=CANCELLED)`, and that row is still mapped to `ABANDONED` on read.)
- **A verdict must state what it observed.** Every criterion carries the command that was run and the
  output it must show, and the engine refuses a verdict that omits it.
- **Each validation gets a fresh scratch directory** to copy into, so a validator that works on a
  copy cannot pick up one an earlier run left behind by accident. (It is offered by name, not
  imposed as the working directory — see below.)
- **An exhausted validation loop escalates** rather than settling as done: `FAIL` at the iteration
  limit reaches `ESCALATED` carrying its reason, since acceptance is the only route to `DONE`
  (§12.2, §14.3).
- **`IDLE` has no timeout**, per Inv-5's explicit exemption; an interrupted transition is instead
  finished at engine startup by orphan recovery.
- **The execution gate is the canon's whole Syntactic level.** It used to be four of the seven
  Level-0 checks; ACCEPTED_RISKS, risk nodes and leaf delegation were surfaced but never blocked a
  start, so a decomposition with an empty register was admitted where §13.1 calls one without the
  register incomplete by definition. All seven gate now (§13.4); `list_holes` names which one, and
  the anti-mock check — an addition with no canon row — deliberately stays out of the gate.
- **The deadline check now also enforces the vertical rule** — a child cannot fall due after its
  parent (§3.4 item 6). It rides in the same check function as CHECK-3, whose own definition stays
  the horizontal Dep rule the canon gives it (§26.5-bis; `formal/README.md`, corner 6).
- **An address held by something else is said out loud.** An open port was read as a running server,
  so `gfso up` on a machine where anything already listened spawned nothing, waited out its retry
  budget, and then reported a server that did not exist — measured at 114 seconds of silence
  followed by a success line.
- **An empty build is not a clean one.** A decomposition that produced no subtasks reported "verified
  clean" — the checks had simply had nothing to fail on — in exactly the case where the model
  provider was unreachable or unauthenticated. It now says that nothing was built.
- **The CLI prints on a Windows console.** This product's own vocabulary (`verifier ≠ executor`)
  could not be encoded in the default code page, and printing it killed the command mid-output; and
  a diagnostic reading a child process's output decoded it with that same code page, so `gfso
  doctor` could crash inside the one command whose job is to work when nothing else does.
- **An upgrade takes effect.** The agent door asked only whether the address was open, so after
  `pip install -U gfso` every session went on driving the process from before the upgrade, with
  nothing said. It now reconciles what is served against what is installed, exactly as `gfso up`
  does — and the server it reconciles is a background service that outlives the session rather than
  exiting twelve seconds after the last one closes, which used to take the open UI with it.
- **The UI says when it has lost the server.** Its only reaction to a closed socket was a silent
  retry, so a stopped server looked exactly like a quiet one: the last graph stayed on screen with
  no indication that nothing behind it was live.
- **`gfso serve` is a whole server.** Typed by hand it mounted no agent door and resolved its
  database against the caller's directory, so it held the one address while every agent session got
  a 404, and it seeded a demo graph into an empty database where the user's work should have been.
  The door is on by default, the database follows the installation, and seeding is opt-in.
- **Stored state carries a schema version.** A database written by a newer gfso is refused by name
  instead of failing as a `KeyError` behind a blank page. The refusal knows one value it must not
  read that way: databases converted by the v4.0 rename tooling carry its "already migrated" mark in
  the same field, written before the field meant a schema version, and are opened and normalised
  rather than turned away as newer than the build that made them.
- **`TIMEOUT` cannot be sent by an agent.** It is the system's finiteness trigger, not one of the
  twelve signals (§14.2), and the tool surface took it like any other: sent on a node awaiting
  validation it settled that node as done-by-timeout, around the AND law, around the independent
  verdict the seam requires, and around the rule that a rejection names its criteria. The tool door
  now admits the twelve signals by name, and the engine refuses a system trigger that carries a
  sender.
- **A decomposition's own graph is checked for cycles.** The acyclicity check walked the dependency
  edges and reported them as the check on `D` — so the rule the canon states about the decomposition
  graph (§10, §13.4) was verified nowhere, and a node could be created as its own parent. Both halves
  are now decided where each is visible: the split's shape when its checks run, and the ancestor
  chain when the edge that would close a cycle is created.
- **Leaf delegation is checked over leaves.** CHECK-6 asked every child for an executor where the
  canon asks it of leaves (§13.4) — a node that decomposes further is accountable through its own
  children — and never checked the one node the canon names when that node had no parent to check it.
- **An unreadable executor report is retried once, then parked out loud.** No signal may be forged
  from a report that does not parse, so the node stays where it is — and the dispatcher's spent key
  meant it was never picked up again: one leaf of a delegated run sat waiting for the rest of the run
  on a single unreadable report, in a graph that looked merely busy. It now gets one retry, and if
  the second report is unreadable too the node is parked with a line saying so and naming what it
  needs (its issuer), instead of silently.
- **The project picker shows what you are working on.** Projects are listed by when each was last
  worked in, newest first, and the picker shows the recent ones rather than every database ever
  created — an installation with a history offered 271 alphabetical entries with the live project
  69th. Nothing is deleted for it: `?project=<name>` opens any of them, and those files are the
  record of finished work.
- **One node, one dispatch.** Two defects met in the delegated path: the dedup claim was a bare
  check-then-add over a set while `dispatch_once` runs from two places by design (the poll loop and
  the transition wake), and the mechanism that made a REVISED node fresh work marked *every* ASSIGN —
  creation included — so a node's claim could be dropped moments after it was made. Together they
  executed one contract twice: two paid agent runs writing the same files. The node's generation
  (iteration, reopens, revisions) now rides in the key, so a revision is a new round with nothing to
  un-remember, and the claim itself is atomic.
- **A roster edited on disk takes effect.** The registry promised a file "editable by hand" and read
  it once, at server start: a rewritten roster was invisible, so agents kept working in the directory
  a previous run had named — the graph looked healthy while the verdicts validated the wrong tree.
- **What a graph COST is now a question the system can answer.** The numbers existed per model
  call, inside whichever verb happened to run, were summarised into a progress line as text and then
  dropped — so nothing could say what a decomposition, a review or a delivery had cost, and anything
  that needed the answer had to reconstruct it from its own side of the wire. Every internal call is
  recorded with the ROLE that made it (decomposer / Level-2 review / validator / executor) and served
  at `/api/usage`, totals and per-role split, with `costed_calls` beside the money so a transport
  that reports no price can never read as free. The UI shows it in the observation window, where the
  model runs already are — not beside the quality metrics, which describe the graph itself and read
  the same for a graph worked entirely by people.
- **An executor's step budget is declared with its role.** `register_agent(..., max_turns=N)` rides
  into the delegated run, so an executor the engine spawns can be given the same envelope as one
  driven from outside; without it two runs of "the same agent" differed in a way nothing recorded.
- **A reconcile that did not stop the server no longer reports a restart.** It returns what actually
  happened — the drift stands, the server was left alone — instead of telling the caller it is now
  talking to current code.
- **A verdict is stamped with the delivery it read.** The record of an independent validation took
  its generation when it was written, not when the run began, so a validator finishing after the node
  had moved on — reworked, reopened, or revised under it — recorded a verdict that read as current and
  satisfied the gate that requires an independent one. The generation is captured at the start of the
  run and now also counts revisions, which neither of the other two counters does.
- **A contract can be revised while its delivery waits.** The canon admits it (§14.3) and prices it
  (§6.3): the node returns for fresh consent and re-delivery. It was refused outright; it is admitted
  now, and the price is charged — a recorded pass for the superseded delivery is voided, so nothing
  completes on a verdict about a contract that no longer stands.
- **The UI reads the check-to-failure-mode routing from the product** instead of a copy in the page,
  which had drifted: a delegation hole was shown as a correspondence defect where the canon routes it
  to feedback (§13.4), and the checks added since were unknown to it. The Level-2 panel also no
  longer offers the risk register as a way to close a causal finding — the register holds risk events
  (§13.1), and an uncovered entailment written into it forbids nothing.
- **Entering a graph hands back its local link.** `use_project`, `create_task` and `auto_decompose`
  return the UI address for the project just acted on; it used to live only in the agent's
  instructions, so whether a human was ever offered a link depended on the model recalling one.
- **One address, computed once.** The server's port was written literally in the CLI defaults and in
  the browser-origin allowance; both now read the single address the rest of the tooling reconciles.
- **An unreadable agent registry, and a dispatcher that fails to start, both say so.** Silent, each
  left every delegated node waiting forever with no line anywhere — the shape that reads as an
  executor doing nothing. A dispatch that raises now reaches the observation panel too, since a node
  whose dispatch failed is never retried.
- **An agent role is registered with the directory it works in.** `register_agent` refuses an
  executor or a validator with no `workdir`, and the transport refuses to spawn an agent without
  one: otherwise both ran where the SERVER stands — the state home — and validated or wrote work that
  is not there. The two failures were silent in different ways: the executor's node was never
  dispatched again, and the validator's node sat in `VALIDATING` with the cause discarded.
- **The server is loopback-only.** It has no authentication and its tool surface can spawn a model
  with shell access in a caller-named directory; with wildcard CORS, any page open in the user's
  browser could drive that chain.
- **No tool call can freeze the server.** Every MCP tool runs in a worker thread: the SDK awaits a
  synchronous tool inline on the event loop, so the Level-2 review — the verb an agent is told to
  run first — stalled the UI, the API and every other session for as long as its model call took.
- **Validating every internal node is a measurement setting, and ships off.** The guarantee sits at
  the delegation seams (§14.5); with the dial on, every node inside one scope got its own
  minutes-long validator, which is the opposite of what the protocol tells the agent to do.
- **Examples do not run when imported**, so walking the package tree no longer spends the reader's
  model tokens, and the shipped `app` object no longer writes a demo graph when it is imported.
- **The validator runs where the work is.** Giving each validation a fresh scratch directory — so
  that one run cannot validate another's leftovers — had made that scratch the validator's working
  directory, and it opened in an empty one: it could not see the delivery and failed correct work,
  citing the empty directory as its evidence. A false `FAIL` at the seam is worse than no
  validation. The scratch is still per-validation and is now offered by name, for copies.
- **`gfso run` goes through the running server.** It opened the database directly, always — a
  second engine over the file the server holds, and therefore a second sequencer over a log whose
  guarantees assume one (Inv-7; §14.3 wants the consumption check and the edge it authorizes in a
  single log-serialized step). With no server up the direct path is still what runs, and is the only
  one there is. `project=<name>` now selects the graph from the shell.
- **A `unittest-checker` is registered with its oracle map.** Without one it could never return a
  verdict, and as the first registered validator it silently disabled any `llm-validator`
  registered after it.

### Removed

- `gfso serve --api-key`, which set a variable nothing read; billing rides `GFSO_BILLING` and the
  ambient `ANTHROPIC_API_KEY`, as documented in `gfso/runtime.py`.
- The shipped default pointing the hidden-test validator at one experiment's oracle map. A
  registration that names no map now says so instead of silently finding nothing.

[0.2.0]: https://github.com/Kirill-Shokhin/GFSO/releases/tag/v0.2.0
[0.1.0]: https://github.com/Kirill-Shokhin/GFSO/releases/tag/v0.1.0
