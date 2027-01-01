# The answers of the agents' door

This document is the regulation of every answer the agents' door (the MCP server) gives: the form of each type of
answer, the fields it may carry, its character budget, and the reason for each. It is to the system's answers what the
canon is to its moves. When an answer changes, this document changes with it, in the same commit:
`tests/test_the_answers_keep_their_regulation.py` renders every verb's answers over a graph of the development graph's
size and fails where an answer passes its form's budget, a verb has no type here, or an answer carries a field this
document does not name.

The JSON of the HTTP door — the page and every program — is not shaped by any of this. The forms are applied at one
place, where the agents' door turns a verb's record into text (`gfso/mcp/text.py:answer_text`).

## Why

An answer carries what its call asked and what its caller does not have yet. The cost is not symmetric. A character
too many is paid on every call of every agent, and it pushes out of the agent's context what it was working from. A
character too few is paid once, by a call of some thirty characters, and only by the agent that needed it. So:

- What the call brought itself (an id, a signal, its arguments) is not said back. What the canon or the verb's own
  description derives is not said either.
- A field with no value, a false and a zero are not said. A record is one line, its fields apart by ` · `, with no
  quotes, braces or brackets.
- The form depends on the type of the object alone (the person: «команды работают не по принят отказан а по типу
  объекта … от названия экземпляра форма меняться не должна»). A read and a move about one object answer in one form.
- A collection is a line of counts, then its members, each in the form of its own type. The members listed are the
  ones the call asked about; the rest are counted.
- Disclosure is by steps, as on the page. The first read is what the page shows before any click; each part the page
  opens on a click is its own call: `section=` of the verb that reads the type (the person: «раскрыть еще один пункт
  это ввести команду на 30 символов а вывалить ненужное - это засрать контекст»).

The measure is what an agent receives on its first read. On the development graph on 12-09 the engineering stream's
first read of the frontier was 47,604 characters, 25,920 of them the statements of nodes it had taken already; an
accepted ACCEPT answered 946, a node of three criteria 4,539, a node of 79 criteria 87,761.

## The types

They follow from the basis of the canon (T, D, Dep, Del, V, §2.8) and the record of the log (§11.6):

```types
Node (T, Del, its state §12.1)
  Criterion (cᵢ and its V) → Check (a pinned command)
  Split (D, its admission §11.5): Part = Node · Dep edge · Review → Finding · Plan = a split before admission
  Flag (a structural check, L0/L1 of the battery §9)
Event (a log entry: time · act · author)
  Move (any signal, an admission, a root's creation, a contract's edit, a setup act) — its outcome is a field
    Held act (a move waiting on a review or an answer) · System work (plan, validation, review, critique)
  Verdict (a signature PASS/FAIL, §10.2, or its absence ⊥)
Party and project · Text (the canon, the protocol)
Collections: the frontier, the graph, the reports, the flags, the moves on a node
```

## Each verb's type

| verb | type |
|---|---|
| signal | move |
| create_task | move |
| edit_criteria | move |
| edit_scope | move |
| edit_accepted_risks | move |
| revise | move |
| reassign | move |
| reopen | move |
| add_dependency | move |
| remove_dependency | move |
| map_criterion | move |
| set_checker | move |
| resolve_report | move |
| tech_report | move |
| start_project | move |
| stop_project | move |
| register_agent | move |
| unregister_agent | move |
| set_mode | move |
| record_verdict | move |
| dispute_finding | move |
| delete_project | move |
| review_decomposition | system work |
| critique | system work |
| validate_result | system work |
| auto_decompose | system work |
| decompose | system work |
| plan | system work |
| refine_plan | system work |
| get_task | node |
| project | node |
| claim_drift | node |
| probe_inputs | node |
| get_review | review |
| get_verdict | verdict |
| use_project | party |
| act_as | party |
| list_projects | party |
| list_agents | party |
| usage | party |
| metrics | party |
| canon | text |
| protocol | text |
| next_steps | collection |
| get_graph | collection |
| tech_reports | collection |
| get_checks | collection |
| list_holes | collection |
| available_actions | collection |

## The forms

A budget is in characters of the answer's text: a fixed part, plus a part per unit the answer holds. `text` counts the
characters of a content the answer quotes whole — a criterion's words, the person's words, a rule's sentence, a plan,
what the go refuses in it, the ids a consequence names, another party's directive on the reader's work —: the form
bounds the frame around a content, never the content. A form of type `any` is taken by an answer of any verb. Every
answer, whatever its form and its path — a refusal, a held act, a section included —, may carry beside its form's fields the lines for the person
(`say`, first), while a server's start holds the project what waits for its Start (`waits`: on a move that landed, a
node and the frontier, there opened by a passed root's result its Start joins) — and on a node whose performing session an
account's limit or its place refused, why, since when, its next try and its issuer's moves (`waits` too) — and, to a chat client, what its run needs
of its customer (`news`, last: nothing wakes a chat client), each whole, their characters on top of the budget; an answer
with nothing to say says `none`.

| form | type | budget | fields |
|---|---|---|---|
| move | move | 40 + 45 per consequence + 1 per text | outcome, state, object, turn, consequence |
| refusal | any | 400 | outcome, why |
| not recorded | any | 400 | outcome, why |
| held | any | 250 + 1 per text | outcome, kind, awaits, advance, until, changed |
| writing | system work | 60 | outcome, handle |
| work | system work | 60 + 40 per failed + 45 per consequence + 1 per text | outcome, verdict, failed, review, parts, advance, consequence |
| plan | system work | 200 + 1 per text + 45 per consequence | plan, path, parts, criteria, text, refused_by_the_go, goal_cuts, beyond, how_to_read, consequence |
| node | node | 200 + 30 per criterion | name, state, holder, turn, criteria, parts, performed |
| projection | node | 200 + 30 per criterion + 110 per part | name, state, holder, turn, criteria, parts, part |
| spec | node | 100 + 1 per text | description, deadline, scope |
| criteria | node | 200 per criterion + 1 per text | criterion, text, asked, check, command, expect |
| criterion | node | 150 + 1 per text | criterion, verdict, text, asked |
| checks | node | 200 + 250 per check | note, check, command, expect, inputs |
| parts | node | 120 per part | part, state, holder, turn |
| deps | node | 200 per dep + 1 per text | dep, met, glue |
| register | node | 300 per risk | risk, predictability, p |
| history | node | 80 per entry | entry, at, signal, by, to, refused |
| entry | node | 100 + 1 per text | at, signal, by, to, refused, reason, result |
| challenge | node | 200 + 1 per text | by, at, reason, answer |
| block | node | 100 + 1 per text | reason, waits_on, what_now |
| drift | node | 100 + 80 per item | versions, narrowed, added, dropped, reworded, procedure_changed, risks_added, risks_dropped, scope_added, reworded_after_refutation, checks_no_longer_run |
| review | review | 300 | review, open, admitted, held, kind, awaits, advance |
| findings | review | 50 + 200 per finding + 1 per text | count, key, kind, part, why |
| record section | any | 12500 | section |
| verdict | verdict | 120 + 40 per failed + 1 per text | verdict, by, at, failed, stale, why, lift |
| criterion verdict | verdict | 150 + 1 per text | criterion, verdict, check, evidence |
| party | party | 200 + 1 per text | you, kind, signs_as, how, project, mode, ui, next, lift, projects, newer, advice |
| projects | party | 60 + 40 per project | projects, active, names |
| agents | party | 60 + 150 per agent | agents, yours, name, kind, model, workdir |
| usage | party | 80 + 60 per stage | cost, tokens, calls, stage |
| metrics | party | 200 | metric, alarm, calls_person |
| text | text | 100 + 1 per text | text |
| frontier | collection | 300 + 50 per node + 1 per text | counts, base, status, plans, run, gate, move, held, kind, awaits, until, ids, advance, also |
| frontier section | collection | 300 + 120 per entry + 1 per text | section |
| graph | collection | 100 + 100 per node + 120 per edge | nodes, edges, mode, part, state, holder, beneath, dep |
| reports | collection | 100 + 80 per report + 1 per text | open, resolved, report, node, by, text |
| flags | collection | 60 + 100 per flag + 1 per text | count, unmet, flag, node, details |
| moves | collection | 300 + 1 per text | state, signals, verbs, signal, outcome, why |

## Each type, and why it is said so

Every example below is an answer of the door, word for word: each block names its case, and
`tests/test_the_answers_keep_their_regulation.py` builds the graph of these examples (`op`, split into `op.pg_n1` …
`op.pg_n8`, `op.pg_n5` engineering's), answers each case through the door and fails where its answer differs from the
block. Times are the run's own clock (`MM-DD hh:mm`). An example with no case is refused by the same test.

### Node

```answer node
Part 5 · VALIDATING · held by engineering · turn user
criteria 0/3: fast_live ⊥ · reads_first ✗ · one_read ⊥
performed chat by engineering on this host
```

`get_task(task_id=…)` answers what the page shows of a node before any click: its name, state, holder, whose turn it is
where that is not its holder (§12.13), each criterion by name with its verdict's mark (✓ pass, ✗ fail, ⊥ none,
§2.3) — up to twelve, the failed first, the rest counted (`… · 67 more`) —, its parts counted by state, and,
once a consent to its version in force stands, who performs it:

```answer node_parts
Operational · EXECUTING · held by user
criteria 0/1: g ⊥
parts 8: EXECUTING 4 · VALIDATING 2 · OFFERED 1 · CANCELLING 1
performed chat by user
```

`performed` says what no state says: `auto`, a registered executor's sessions, or `chat`, the holder's own; by whom, where
and from what commit as that ACCEPT's row records, what it does not record left out; and, of an executor, the models
sessions on the node ran on since the consent in force, as the usage ledger says (`performed auto by exec-1 on this
host, models …`), never the one its role names now: an earlier version's stay on the ledger, and a call refused before
it ran names none.

About 180 characters for a leaf of three criteria (4,539 on 12-09), about 700 for a node of 79 (87,761 on 12-09; its
79 names alone were 3,684 on 12-10). The
description, the deadline and the criteria's words are what an executor needs once, when it takes the node; a reader
who only asks where the node stands needs none of them.

Each part the page opens on a click is its own call, `get_task(task_id=…, section=…)`:

- `spec` — the description, the deadline, the scope.
- `criteria` — every criterion whole with its pinned checks: what is read before `edit_criteria`, which takes them
  back whole (a read that dropped a pinned check made the next edit destroy it).
- `criteria/<name>` — one criterion: its mark, its words, and the person's words it carries, the one way his words
  reach the executor:

```answer criterion
reads_first · ✗ · only visible nodes are fetched at open
asked: «чтение ноды - 150 символов»
```

- `criteria/<name>/checks` — its pinned checks, each by its command and what it expects. `probe_inputs(task_id=…)` answers
  the same checks with the inputs they read, to run them by hand:

```answer checks
#1 · check reads_first · expect it holds
```

- `parts` (each by its id under the node read, written without it), `deps` (each producer, met or not, and its glue
  — the node is the call's own), `register` (the accepted risks as recorded).
- `history` — the log of the node, one line an entry; `history/<n>` one entry whole, its reason and its result.
- `challenge` — the challenge standing: who raised it, when, its reason, and who answers it with which signals;
  `block` — what the block said, and what it waits on.

```answer spec
part 5
deadline MM-DD hh:mm
```

```answer criteria
fast_live · fast_live description
#1 · check fast_live · expect it holds
reads_first · only visible nodes are fetched at open · asked: «чтение ноды - 150 символов»
#1 · check reads_first · expect it holds
one_read · one_read description
#1 · check one_read · expect it holds
```

```answer parts
pg_n1 · EXECUTING · user
pg_n3 · EXECUTING · user
pg_n4 · EXECUTING · user
pg_n5 · VALIDATING · engineering · turn user
pg_n6 · VALIDATING · user
pg_n7 · OFFERED · user
pg_n8 · CANCELLING · user
pg_n2 · EXECUTING · user
```

```answer deps
op.pg_n1 · not met · reads it
```

```answer register
none
```

```answer entry
MM-DD hh:mm · ACCEPT · engineering · → EXECUTING
```

```answer challenge
user · MM-DD hh:mm
its criteria contradict each other
answered by user: signal(task_id=op.pg_n7, signal=ACCEPT_CHALLENGE, new_spec=<the whole corrected contract>) or signal(task_id=op.pg_n7, signal=REJECT_CHALLENGE, justification=<why>)
```

```answer block
reason: its producer is not there
waits on op.pg_n3
finish op.pg_n3 — when they pass, its issuer user lifts it (RESOLVE_BLOCK, §12.4): the system makes no move of an issuer it does not hold
```

`project(task_id=…)` is the node and each of its parts on a line, what an author or a checker reasons over first; its
sections are `get_task`'s. `claim_drift(task_id=…)` answers what of the contract moved since it was authored, each kind
where it is not empty, counted, with up to twelve of its items by name; `section=<kind>` reads its records (a root's
checks no longer run, said as records, were 282,649 characters on 12-10). No answer says a record as JSON: a record is
its fields, `<key> <value>`:

```answer projection
Operational · EXECUTING · held by user
criteria 0/1: g ⊥
parts 8: EXECUTING 4 · VALIDATING 2 · OFFERED 1 · CANCELLING 1
pg_n1 · EXECUTING · user
pg_n3 · EXECUTING · user
pg_n4 · EXECUTING · user
pg_n5 · VALIDATING · engineering · turn user
pg_n6 · VALIDATING · user
pg_n7 · OFFERED · user
pg_n8 · CANCELLING · user
pg_n2 · EXECUTING · user
```

```answer drift
versions 1
```

A part with nothing in it answers `none`:

```answer section_empty
none
```

### Event

The log is a node's section (`history`), its reason one entry's (`history/<n>`):

```answer history
#0 · MM-DD hh:mm · ASSIGN · user · → OFFERED
#1 · MM-DD hh:mm · ACCEPT · engineering · → EXECUTING
#2 · MM-DD hh:mm · DELIVER · engineering · → VALIDATING
```

### Move

```answer accepted
accepted · EXECUTING
```

```answer delivered
accepted · VALIDATING · turn user
held: no checker · lift: set_checker(task_id=op.pg_n5)
```

One form for every move — a signal, an admission, a root's creation, a contract's edit, a setup act — because a move
is a signal with its payload (canon §11–12): what became of it, the state it left, whose turn it is where it is
another's, and only what changes the next step. The bare accepted answer is at most 40 characters (the person: «твой
принят это 25 символов»). Where the move left something undone, one consequence line follows, at most 45 characters
past the values it names, with the move that lifts it where one does — an ACCEPT whose producers have not passed, a
CANCEL that leaves criteria uncovered, a delivery at a seam with no one to check it (above), a chat's ACCEPT with no
place of work (`no start recorded · lift: signal(task_id=…, signal=ACCEPT, place=<tree>)`), a PASS signed over a FAIL beside it (`over FAIL: …`), a BLOCK
that closed a cycle of Dep (`cycle: …`), a DELIVER of a commit and that commit alone (`delivered: commit …`):

```answer cannot_start
accepted · EXECUTING
cannot start: waits on op.pg_n1
```

```answer uncovers
accepted · CANCELLING
uncovers: op/g · lift: map_criterion(parent_id=op, criterion_name=g, child_id=<child_id>)
```

A refused move says what refuses it and the one move that lifts it, in the words of the rule that refused it — never
every unmet check of the node (6,219 characters on a refusal by state, 12-09): at most 400.

```answer refused
refused · DELIVER is not admitted by state OFFERED (§12.4) — admitted here: ACCEPT, CHALLENGE, CANCEL, ASSIGN
```

A move whose outcome the log does not hold says it is not recorded, whose it is and what to do with it (`send it
first`, `wait`, `same call again joins it`, `leave anyway: same call, confirm=true`):

```answer not_recorded
not recorded · CANCEL was not taken by the engine in time and is withdrawn: it is not on the log and will not be. Nothing refused it — send it again
```

Every move an answer names is written as the call that makes it, each argument by its name (`set_checker(task_id=…)`),
an argument the reader supplies as `<its name>` — the engine's own words included: it writes each move it names so,
every argument the verb requires present or a placeholder, and the door never parses prose. The check parses every
call-shaped text of every answer against the door's own schema of the verb.

### Held act

```answer held_review
held · a split's admission · awaits review · advance: review_decomposition(task_id=op.pg_n3, draft=true)
```

An act held for its review is the caller's move not yet in force, one form for its whole life: awaits review → awaits
answers to N → answered → landed, withdrawn by its author (`auto_decompose(root_id=…, withdraw=true)`), or let go at
its bound. Every move on a held act carries `draft=true`: without it a call hits the live node. An act made over one
held before it says, on a second line, what the held act now holds and what this act changed of it — its own outcome,
said item by item where it fits: an agent that sent two children over a held split of twelve learns the other ten
stand. The advance is said once — the procedure written out whole was 1,141 characters in the held answer and again
on each of 17 frontier lines.

### System work

The same move. Where the work ended within the call, the first line of what it made (`accepted · review: open 3`,
`accepted · FAIL · failed: reads_first`, `accepted · parts 14`); where it did not, where its answer will be (`writing ·
<handle>`). A review's advance is said only where it is the caller's: on an answered held act, its landing. The ids of
the parts an admission made are `get_task(task_id=…, section=parts)`'s:

```answer work
accepted · review clean
advance: auto_decompose(root_id=op.pg_n3, land=true)
```

A plan is the one object whose meaning is its whole text: its customer answers for the result, and a plan file read
from outside the person's folder stopped an AUTO client on a permission prompt. So its answer is its handle and size,
the lines for the person first, then `refused by the go:`, a `cut from the goal:` for each goal criterion a repair
removed, reworded or loosened (its text before and after), and `beyond:` (criteria the person never asked for), the
text whole last; a plan past what one answer holds is read at its path. An `auto_decompose` that built nothing, for the
goal keeps a criterion the admission refuses, answers in this form too: the plan it wrote, for a note to mend.
The page reads the same file (`GET /api/plan`), what its review left in sentences for the person: `undecided_told`, and
`unread_told` — where the go is held because a reading of the review gave no answer, what was not read and that a note on
the plan has it read again; empty wherever the go is not held on that.
While a plan is written, its answer is its handle, and the frontier of its project names it under `plans` (the run's own
home is written `<data>`, a handle `<handle>`):

```answer writing
say: The plan is being written (about 3–8 minutes on a small task): `plan(writing="<handle>")` answers it once written, and `next_steps` names it under `plans`. `gfso wait project=plan` in the background exits when it is written; its output is the step that follows — read it when it exits, the exit notice alone does not carry it.
writing · <handle>
```

```answer frontier_plans
no move of yours
plans · writing <handle>
```

```answer plan
say: Write to the person now, before any other call: it splits into core, io; the review left 0 thing(s) the goal asks undecided; and any decision in the file they never asked for. Its review could not be had, so the go is held until that is answered: `refine_plan(plan=path, note='read it again')`, then read the new file; or the person answers it on the go they give.
plan · <data>/plans/1fbe49d2a0f0.gfso · parts 2
text:
format = "gfso-plan/1"
goal = '''
Build ./wc2.
It counts lines, words and bytes; a missing file exits 1.
'''
notes = []

[plan]
name = "wc2"

[[plan.root_criteria]]
name = "counts"
description = "counts match wc"

[[plan.root_criteria.check]]
behaviour = "make && ./wc2 {inputs}/a.c behaves"
command = "make && ./wc2 {inputs}/a.c"
expect = "1 3 29"
exact = true

[plan.root_criteria.check.inputs]
"a.c" = "sha256-5be8d5a85864e018"

[[plan.root_criteria]]
name = "errors"
description = "a missing file exits 1"

[[plan.root_criteria.check]]
behaviour = "./wc2 nope; echo $? behaves"
command = "./wc2 nope; echo $?"
expect = "1"

[[plan.subtasks]]
id = "core"
name = "counting"
description = "the counter"
writes = ["wc.c"]
runs = []

[[plan.subtasks.criteria]]
name = "c1"
description = "counts bytes"

[[plan.subtasks.criteria.check]]
behaviour = "./core_test behaves"
command = "./core_test"
expect = "OK"
exact = true

[[plan.subtasks]]
id = "io"
name = "files"
description = "opens files and stdin"
writes = ["io.c"]
runs = ["root.core"]

[[plan.subtasks.criteria]]
name = "i1"
description = "opens"
depends_on = "core"

[[plan.subtasks.criteria.check]]
behaviour = "./io_test {inputs}/a.c behaves"
command = "./io_test {inputs}/a.c"
expect = "OK"

[plan.subtasks.criteria.check.inputs]
"a.c" = "sha256-5be8d5a85864e018"

[[plan.mappings]]
criterion = "counts"
child_id = "core"

[[plan.mappings]]
criterion = "errors"
child_id = "io"

[[plan.deps]]
from = "core"
to = "io"
glue = "opens"
reads = ["wc.c"]

[[plan.accepted_risks]]
item = "an unmodelled environment fault"
predictability = "EXTRAORDINARY"
justification = "no precedent in this environment"
invalidation_condition = "one occurs"
p = 0.01
impact = "the run stops and is resumed"
component = ""
denial = false

[plan.denial]
p = 0.1
justification = "two parts may not compose"

[[plan.scope]]
item = "options (-l, -w) — not asked"
why_out = ""

[fit]
executor = ""
whole_volume = "~300 lines"
whole_fits_one_session = false

[[fit.parts]]
id = "core"
volume = "~200 lines"
fits_one_session = true

[[fit.parts]]
id = "io"
volume = "~80 lines"
fits_one_session = true

[review]
by = "m"

[inputs]
sha256-5be8d5a85864e018 = '''
int main(void) {
	return 0;
}
'''

```

A note's round that took a check out of the goal, its plan past what one answer holds:

```answer plan_cut
say: Write to the person now, before any other call: it splits into core, io; the review left 0 thing(s) the goal asks undecided; and any decision in the file they never asked for. Tell them what a repair cut from the goal's criteria (goal_cuts): «counts» was changed, no longer checked: a table whose columns do not line up; a note can ask for one back. Its review could not be had, so the go is held until that is answered: `refine_plan(plan=path, note='read it again')`, then read the new file; or the person answers it on the go they give.
plan · <data>/plans/48fd215571cf.gfso · parts 2
cut from the goal: counts · no longer checked: a table whose columns do not line up
before: counts match wc
- pinned check — make && ./wc2 {inputs}/a.c behaves: `make && ./wc2 {inputs}/a.c` → expect (the whole output): 1 3 29 (`{inputs}` = 1 file(s) pinned with this probe: a.c@9e91b35b)
- pinned check — columns are aligned: `./wc2 a | ./aligned` → expect (a part of the output): yes
after: counts match wc
- pinned check — make && ./wc2 {inputs}/a.c behaves: `make && ./wc2 {inputs}/a.c` → expect (the whole output): 1 3 29 (`{inputs}` = 1 file(s) pinned with this probe: a.c@9e91b35b)
«- pinned check — columns are aligned: `./wc2 a | ./aligned` → expect (a part of the output): yes»: read twice as not asked by the person's words: cut
read `text` whole, the file at `path` if there is none (the [inputs] at its end are the checks' files, named by hash); a check whose `expect` its command cannot print will fail correct work: that is a note. A note → refine_plan(plan=path, note=note); the go → auto_decompose(plan=path)
```

### Verdict

```answer verdict_fail
say: The verdict on 'op.pg_n5' is the person's: show them the validator's verdict on each criterion (`per_criterion` here) — ask them, and sign what they decide: `signal(task_id=op.pg_n5, signal=FAIL)`, or they sign on their page
FAIL · instrument · MM-DD hh:mm · failed: reads_first
```

```answer verdict_no_report
⊥ · not validated · lift: validate_result(task_id=op.pg_n6)
```

```answer verdict_never
⊥ · not validated
```

A ⊥ names the one move its record offers first; a delivery no report reached, a run of the validator; a node never
delivered, none — nothing but its work lifts it. `get_verdict(task_id=…, criterion=<name>)` opens one criterion: its mark, the
check that ran, what it observed:

```answer verdict_evidence
say: The verdict on 'op.pg_n5' is the person's: show them the validator's verdict on each criterion (`per_criterion` here) — ask them, and sign what they decide: `signal(task_id=op.pg_n5, signal=FAIL)`, or they sign on their page
reads_first · ✗ · check reads_first
evidence: ran `check reads_first`: 41 fetched, 3 expected
```

The executor's report and every way out of a ⊥ are not in the verdict's first read (2,141 and 1,684 characters on
12-09).

### Review

A review's first read is how many of its findings stand open of all it made, and an act held on the node in the held
act's form:

```answer review_held
review · none
held · a split's admission · awaits answers to 1 · advance: dispute_finding(task_id=op.pg_n4, criterion=<key>, draft=true, why=<why>)
```

```answer review_answered
review · none
held · a split's admission · answered · advance: auto_decompose(root_id=op.pg_n1, land=true)
```

`get_review(task_id=…, section=findings)` lists the open findings — a held act's own where one is held, the ones its
`awaits answers to N` counts — each by the key `dispute_finding` takes as it stands, its kind, which decides the answer
it takes (§9.7): `undecided`, `conflict`, or the criterion's verdict, the part it sits on, and what the review said of
it — the kind and the part only where the key does not say them already (an undecided finding's key names both: said
again, a review's findings were 4,535 characters on 12-10); the key is the review's own words, counted as quoted: the
reader answers each from this read alone.

```answer findings
findings open 1
c4 · insufficient · insufficient: no part of the split pins what it names
```

`section=<path>` reads any part of the review's record by its path, a leaf a line, paged past 12,000 characters;
`whole=true` lists those parts:

```answer record_section
task_id: op.pg_n4
verified: false
execution_admitted: false
open: no current review
gate_passed_means · 213 chars
draft_review · 12 entries · 3635 chars
```

### Party, project, text

```answer enter
say: The person does not see this tool's answer: write this link in your reply's text now, on a line of its own with nothing else on it, not in thinking: http://127.0.0.1:8000/?project=doc — then, on other lines: it shows the work; every role runs on claude-haiku-5-5, the most tested and cheap, say if another suits; only what is committed enters; their branch is not touched and the result comes as branch `gfso/doc/accepted`.
you user · project doc · http://127.0.0.1:8000/?project=doc · next: signal(task_id=op.pg_n1, signal=ACCEPT)
```

Entering a project names its next move (`tools.next_for`, the one place it is said): the first of the frontier that is
the caller's, as the call that makes it — a held act's advance with `draft=true` —, or whose the graph waits on: an
agent that entered an empty project and heard no next move did the whole task outside the graph
(GB_coreutils_tmlowg001, 2026-10-09). Its first line is for the person, the page's link. `usage` answers money,
tokens and calls (`detail=true` by stage), `metrics` the quality vector (`section=<path>` a part of it):

```answer metrics
q_T 1.00 · q_Dep 1.00 · q_Del 1.00
```

```answer projects
projects 2 · active default
default, doc
```

```answer agents
agents 0
```

```answer usage
$0.00 · 0.0M tokens · 29 calls
```

`canon` and `protocol` answer the text of the section asked:

```answer text
2.7

### 2.7. Dependency

**Dependency (Dep).** Dep ⊂ T × T is an acyclic relation: if criteria(t_b) references the result of t_a, then (t_a, t_b) ∈ Dep *(defined)*.

Coherence: (t_a, t_b) ∈ Dep ⟹ deadline(t_a) < deadline(t_b) *(defined)*.

D fixes the vertical links, Dep the horizontal ones between branches; Dep carries causal dependence D does not contain, so it is an independent primitive, from T + D *(derived)*.


```

### Collections

The frontier (`next_steps`) answers what the reader has to do:

```answer frontier
your moves 9 · the person's 1 · under op
PASS|FAIL 1: pg_n6
DELIVER 3: pg_n1, pg_n3, pg_n4
ACCEPT 1: pg_n7
CONFIRM_CANCEL 1: pg_n8
FAIL 1: pg_n5 · user's, the person's: show them, and send what they decide
held · a split's admission · answered 1 · first until MM-DD hh:mm · pg_n1 · advance: auto_decompose(root_id=<id>, land=true)
held · a split's admission · awaits answers 1 · first until MM-DD hh:mm · pg_n4 · advance: dispute_finding(task_id=<id>, criterion=<key>, draft=true, why=<why>)
held · a split's admission · awaits review 1 · first until MM-DD hh:mm · pg_n3 · advance: review_decomposition(task_id=<id>, draft=true)
also: taken 5 · offered 1 · waiting 1
```

Each node the reader can act on by its id and its move: the move its step's directive names, carried by the step as
data (`call`, set where the engine chooses the directive — `frontier.call`), never guessed from the step's kind. A
taken whole whose part is the reader's to take is that part's `ACCEPT` (its id the part's), never the whole's
`DELIVER` — named so, the engine took the DELIVER of a whole with eight parts unfinished (12-10) —; a delivery whose
verdict on record is FAIL is `FAIL`; one the reader judges is `PASS|FAIL`; a step whose directive names no move of his
is `wait`. A move that is the person's own is counted as the person's, never the reader's, and every reader — the
person's own agent too — reads beside it, here, on entering and in `section=person`, that it is theirs: show them, and
send what they decide — no quote of theirs asked, their login signs it (told only whose it was, an agent answered
their dispute in their name). The ids a move or a held group names are counted as quoted: they are the reader's handles, as long as
the graph made them. The moves of another party on his own work by whose they
are (`user's ACCEPT_CHALLENGE 1: …`); his held acts by kind and what they await, the advance said once per group; the
rest counted. `complete` only when the root is accepted, `stuck · <the directive for the person>` only when the run is
stuck. Ids under the read's root are written without it, the root itself `.`. One call opens each section,
`next_steps(section=…)`, a line an entry: `steps` (each step with its name and what its check left unmet — the
reader's own moves are the canon's, no directive restates them —, and `waits:` where its performing session waits for
its next try), `person` and `challenge` (another party's move on
the reader's work, its directive whole), `held`, `taken`, `offered`, `waiting` (a rule said once over the waits it
holds), `refuted`, `flags`, `others`:

```answer frontier_held
pg_n1 · a split's admission · answered · until MM-DD hh:mm
pg_n4 · a split's admission · awaits answers to 1 · until MM-DD hh:mm
pg_n3 · a split's admission · awaits review · until MM-DD hh:mm
```

A go held for its review is a step of whoever moves it, `mine` where that is the reader: whoever gave it has its landing
once answered, and, where the answers are another's, the go given again on the plan repaired or its withdrawal; whoever
the answers are his has those. Where it is not the reader's (`mine: false`), the moves it lists are those of the party it
names (`performed_by`): of the reader the door takes the review, and the rest only where he answers for that party.
Whoever accepts the goal may take back a go another party gave on it (`auto_decompose(root_id=…, withdraw=true)`), and
nothing else of that go is his. Read as data (`POST /api/run/next_steps`), a step of a go given on a plan file names that
file, `plan`, as its page does (`GET /api/plan`, `path`): `C:\work\gfso\data\plans\b6eaaf4113f9.gfso`.
Every step of a kept go names the plan file the go itself was given on, `go_plan`, `null` where it was given on a plain
request. The two differ where a go is kept beside an act of its giver's held before it, its checks having stopped it or itself
waiting on that act: `plan` is the file the held findings are of, `go_plan` the later go's. `over_held` says it in every shape,
a held act given on a request or made by hand, whose step has no `plan`, included: true where the findings are of an earlier go
of the same giver, or of his hand's act before it. That act's withdrawal, the kept go staying, is then the lift `withdraw_held`,
and there is no `withdraw`: that lift is of the step's own go. On a node that stands the later go, landed, waits on what the
held act's review left, and so does one given on a plan without some part of the held one; `awaits` says what of it is missing
(`answers to N`, `the review again`, `review`); nothing missing, it reads `answered`, or `a new plan` where the go's checks
stopped it. An act he makes by hand there after the kept go is what `land=true` makes: the step is then that act's own,
`go_plan` `null`, `over_held` false, and its landing takes the go's place. An act of another party's held there is no part of a
go's step: its findings stand in a step of their own, under whoever it is of (`performed_by`), and the go, which no `land=true`
lands while that act is held, has one lift, `again`. An answer of a go, a landing or a withdrawal says under `ended` each act
held there, or go kept there, that it took the place of or that went with it, and so to an agent, a line each.

A node's statement is its own read (`get_task(task_id=…, section=spec)`), never the frontier's.

The graph (`get_graph`) is its nodes in a part's form with what lies beneath each, and its Dep edges. The flags
(`get_checks`, `list_holes`) are the unmet structural checks, each with what it found, the met counted; an empty list
is no Level-2 verdict. The moves on a node (`available_actions`) are the signals open and to whom, the verbs, and each
withheld signal in a refusal's form. The reports (`tech_reports`) are counted and each said with its text:

```answer graph
nodes 9 · edges 1
op · EXECUTING · user · beneath 8
op.pg_n1 · EXECUTING · user
op.pg_n3 · EXECUTING · user
op.pg_n4 · EXECUTING · user
op.pg_n5 · VALIDATING · engineering
op.pg_n6 · VALIDATING · user
op.pg_n7 · OFFERED · user
op.pg_n8 · CANCELLING · user
op.pg_n2 · EXECUTING · user
op.pg_n1 → op.pg_n2
```

```answer flags
checks 12 · unmet 0
```

```answer moves
OFFERED · ACCEPT user, CHALLENGE user, CANCEL user, ASSIGN user
verbs edit_criteria, revise, reassign, map_criterion, dispute_finding, edit_accepted_risks, create_task, decompose, auto_decompose, edit_scope, set_checker, add_dependency, remove_dependency
```

```answer reports
reports open 1
tr-1 · op.pg_n7 · user · the door said a move it refuses
```

### Every field

Each field a form's row names is said by some example; these are the ones the cases above leave unsaid — a refused
entry of the log, a scope, a split's register, a node's checks to run by hand, a drift of every kind, an act made over
a held one, a move's object, the connection itself, money by stage, the roster, a resolved report, a withheld signal,
an unmet structural check by node, the frontier of a run a server's start holds and of a stopped one, its plan review
off:

```answer history_refused
#0 · MM-DD hh:mm · ASSIGN · user · → OFFERED
#1 · MM-DD hh:mm · DELIVER · user · refused
#2 · MM-DD hh:mm · CHALLENGE · user · → CHALLENGED
```

```answer entry_refused
MM-DD hh:mm · DELIVER · user · refused
reason: DELIVER is not admitted by state OFFERED (§12.4) — admitted here: ACCEPT, CHALLENGE, CANCEL, ASSIGN
result: r
```

```answer spec_scope
part 1
deadline MM-DD hh:mm · scope what the page draws first
```

```answer register_split
fixture · EXTRAORDINARY · 0.01
this split's composition claim, denied at contact (the parent fails while every child passes) · 0.1
```

```answer probes
no criterion of this node pins files with its check — every command reads the delivered artefact as it stands
```

```answer drift_moved
versions 4 · narrowed · added 1: drawn_first · dropped 1: one_read · reworded 1: reads_first · procedure changed 1: reads_first · risks added 1: a slow disk · risks dropped 1: this split's composition claim, denied at contact (the parent fails while every child passes) · scope added 1: what the page draws first · reworded after refutation 1: reads_first
```

```answer held_changed
held · a split's admission · awaits review · advance: review_decomposition(task_id=op.pg_n3, draft=true)
Made over op.pg_n3#split#user, held on op.pg_n3 by its author: it now holds children op.pg_n3.p, op.pg_n3.q; drops none; of the held act, by this one: children op.pg_n3.q added; mappings op.pg_n3.q added.
```

```answer filed
accepted · tr-2
```

```answer who
you user · kind agent · signs as user · test
```

```answer usage_detail
$0.00 · 0.0M tokens · 37 calls
undecided-obligations · $0.00 · 15 calls
l2-checker · $0.00 · 22 calls
```

```answer agents_listed
agents 1 · yours doc-exec
doc-exec · llm-executor · claude-sonnet-5-5 · <data>/repo
```

```answer work_parts
accepted · parts 1
```

```answer reports_resolved
reports open 1 · resolved 1
tr-2 · user · the frontier named a move the door refused
```

```answer withheld
VALIDATING · FAIL user, CANCEL user, ASSIGN user
verbs edit_criteria, revise, reassign, edit_accepted_risks, edit_scope, set_checker, add_dependency, remove_dependency
PASS · refused · PASS is refused here: cannot PASS op.pg_n5: the project's validator recorded this delivery FAIL on reads_first, and op.pg_n5 is a seam the person issued whose check is the project's validator's — his appointment, or the default between him and his own agent in his chat — so before its result is brought to him the validator checks it against every criterion, his words' included (the author, 2026-11-20: «на шве … должен стоять обязательный … и не даст сказать готово»; 2026-11-23: «издатель назначает валидатора и точка»); no later record of his hand turns it into a pass. Signal FAIL with those criteria — its holder repairs and re-delivers what the FAIL indicts (§12.16 (ii)) — or, where the validator's own pinned probe is what is wrong, revise the criterion (`edit_criteria(task_id=op.pg_n5, criteria=<criteria>)`).
```

```answer flags_unmet
checks 12 · unmet 1
CHECK-1:coverage · uncovered criteria: g_all_drawn
```

```answer holes_unmet
holes 1
CHECK-1:coverage · op · uncovered criteria: g_all_drawn
```

```answer frontier_until_start
your moves 10 · others 1 · under op
run waits for Start · plan review off
ACCEPT 2: ., pg_n1
ACCEPT_CHALLENGE|REJECT_CHALLENGE 1: pg_n7
decompose 1: .
DELIVER 2: pg_n3, pg_n4
CONFIRM_CANCEL 1: pg_n8
held · a split's admission · awaits review 2 · first until MM-DD hh:mm · pg_n3, pg_n1 · advance: review_decomposition(task_id=<id>, draft=true)
held · a split's admission · awaits answers 1 · first until MM-DD hh:mm · pg_n4 · advance: dispute_finding(task_id=<id>, criterion=<key>, draft=true, why=<why>)
also: taken 3 · offered 2 · waiting 1
held since MM-DD hh:mm: the project stood with nobody running it, and the system starts nothing here by itself until Start (`start_project`, or Start on the page). Every party's own move lands; a PASS that needs the validator waits for Start, or for a party's own `validate_result`; deadlines run as always
```

```answer frontier_stopped
your moves 10 · others 1 · under op
run stopped · plan review off
ACCEPT 2: ., pg_n1
ACCEPT_CHALLENGE|REJECT_CHALLENGE 1: pg_n7
decompose 1: .
DELIVER 2: pg_n3, pg_n4
CONFIRM_CANCEL 1: pg_n8
held · a split's admission · awaits review 2 · first until MM-DD hh:mm · pg_n3, pg_n1 · advance: review_decomposition(task_id=<id>, draft=true)
held · a split's admission · awaits answers 1 · first until MM-DD hh:mm · pg_n4 · advance: dispute_finding(task_id=<id>, criterion=<key>, draft=true, why=<why>)
also: taken 3 · offered 2 · waiting 1
```

## What no answer carries

A legend of directive templates (1,832 characters on 12-09) · a held act's lift written out per frontier line (6,276)
· the statements of the nodes the reader has taken (25,920) · a `next` about another node on every move (~520) · the
first contract beside the contract (up to 24,876) · every criterion with its commands in a node's first read (up to
62,200) · the ids of an admission's parts (up to 6,000) · every way out of a ⊥ (1,684) · the executor's report in a
verdict's first read (2,141) · every unmet check of a node in a refusal (6,219) · the procedure in a refusal (~1,300) ·
"one call away" lines · the method in a step · empty fields.

## The hints that stay

Every hint an answer carries is here; the reason is the same for each but the third: the next move is known to the
system alone, and without it the agent stands still.

1. The lifting move: in a refusal, in a ⊥ verdict (`lift: …`), in a consequence of an accepted move (`held: no checker ·
   lift: set_checker(task_id=…)`, `no start recorded · lift: signal(task_id=…, signal=ACCEPT, place=<tree>)`).
2. The advancing move of a held act (`advance: …`), only the caller's own.
3. The next move on entering a project (the third reason: an agent that heard none worked outside the graph).
4. In `not recorded`, what to do with the move not yet decided: `send it first` · `wait` · `same call again joins it` ·
   `leave anyway: same call, confirm=true`.

There are no others. `turn <party>`, `say:`, `refused by the go`, `beyond`, a plan's path are fields, not hints.
