// EVERY HINT AND POPOVER THE PAGE GIVES, written here — what is said where, and why there.
// The rule (the author, 2026-10-27): what is easy to remember once read goes to the KEY under «?»; what a reader needs
// almost every time stands as a LABEL beside the thing; a HOVER adds what the thing itself does not show and never
// repeats it; a POPOVER a click opens carries its title and caption set apart from its items. So four kinds:
//   KEY      — the «?» popover: the graph's arrows, the marks (dot, cross, ⊥), the deck's counts.
//   LABEL    — words drawn beside a thing because the reader needs them each time: the timeline's bar kinds (KIND), the coverage cells' states (CELLS). The kinds of token (TOKENS) are the key's: the Models bar
//              says each on its own segment's hover. PASS and
//              FAIL are no label: the key says them once.
//   HOVER    — `hover(head, …rows)`: one thing's detail, the first line its heading; `card()` lays it out for a view
//              that draws its own tip (the graph, the timeline, progress, spend, models).
//   POPOVER  — `pop(title, caption, items)`: the header's tech reports and quality, and the key itself.
// No other module writes a `title`, a tip card or a popover row: tests/test_hints_live_in_one_place.py is red on one.
// WHAT ELSE THE PAGE SAYS, AND WHERE — so an analysis starting here misses nothing:
//   here too — the words for a run's facts, shown as content in the panel, the deck and Events and reused by the tips:
//              KIND, levelName, roundsLine, waitWords, failedWords, EDGE_NOTE.
//   vocab.js — the protocol's words: state labels, closureNote/byHand (how a node closed), PLAN_COST.
//   dialogs  — askInPage questions and notices, the text of an act being confirmed (header.js stop/start,
//              projects.js delete, acts.js, goal.js); forms' own field help (index.html goal panel, goal.js).
//   work.js  — the line under the Models table naming sessions that spent nothing (content, not a hint).
import {esc} from './dom.js';
import {dur, hm, hms, usd, money, NOT_REPORTED, tok, pct, cap, plural} from './fmt.js';
import {S, agentName, topWord} from './state.js';
import {statesIn, label, TOKENS, WRITES, nameOf} from './vocab.js';

// ── the renderers ──
const lines = xs => xs.flat(Infinity).filter(Boolean).map(String);
// what the project's time does under a stop, as the engine says it (`time_held`); nothing where it does not
export const CLOCK = {
    stopped: held => held == null ? '' : held ? 'Its time is held: no deadline or timeout runs out meanwhile' : 'Deadlines run on as always',
    stood: held => held == null ? '' : held ? 'The time it stood is left off every deadline and timeout' : 'Deadlines ran on while it stood',
};
// a hover on any element: the page's one tip reads `data-tip` (tip.js); the browser's own `title` box is never drawn
export const hover = (head, ...rows) => head ? ` data-tip="${esc(lines([head, rows]).join('\n'))}"` : '';
// a tip's card: the heading, a state badge where one is given, then one row per line — plain text, escaped here
// …a heading may carry its figure apart, at the right (`head\tfigure`), and a row may be a SHARE drawn as a filled line
// with its percent at the end (`meter()`): a percent run on after a sum in one line read as mush (the author, 2026-10-27)
const METER = '\u0007';
// …its figure at the end is the percent, or the sum the share is of (a role's cost)
export const meter = (label, share, figure = '') => `${METER}${label}\t${share}\t${figure}`;
// …and a meter may carry a mark on its own scale (`at`): a budget beside where a session stopped, its fill in the accent past it
export const meterAt = (label, share, figure, at) => `${meter(label, share, figure)}\t${at}`;
const row = r => { if (!r.startsWith(METER)) return `<div class="tt-row">${esc(r)}</div>`;
    const [label, share, figure, at] = r.slice(1).split('\t'), p = pct(+share), over = at && +share > +at;
    return `<div class="tt-meter"><span>${esc(label)}</span><i><b${over ? ' class="over"' : ''} style="width:${p}"></b>${at ? `<u style="left:${pct(+at)}"></u>` : ''}</i><em>${esc(figure || p)}</em></div>`; };
// A TIP STAYS ON THE SCREEN: a list longer than a tip can hold says its first rows and how many more — a header chip's 105
// rows stood 5600 px tall, off the window both ways (critic, 2026-11-13); the whole list is where the chip leads
const TIP_ROWS = 16;
const shortened = rs => rs.length <= TIP_ROWS ? rs : [...rs.slice(0, TIP_ROWS - 1), `… and ${rs.length - TIP_ROWS + 1} more`];
export const card = (head, rows = [], badge = '') => { const [h, figure] = head.split('\t');
    return `${h ? `<div class="tt-name${figure ? ' tt-split' : ''}"><span>${esc(h)}</span>${figure ? `<b>${esc(figure)}</b>` : ''}</div>` : ''}${badge}`
        + shortened(lines(rows)).map(row).join(''); };
// a popover: its title and the caption saying what it lists, set apart from the items; an item is a heading (a glyph
// before it, a value and a tag after it, a link at its end) and what it means; `group` starts a new group of items
const item = it => it.group ? `<div class="hp-group">${esc(it.group)}</div>`
    : it.key ? `<div class="hk-row"><span class="kg">${it.glyph || ''}</span><b>${esc(it.head)}</b>${it.means ? `<span>${esc(it.means)}</span>` : ''}</div>`
    : `<div class="hq-row"><div class="hq-head">${it.glyph || ''}<b>${esc(it.head)}</b>${it.val || ''}`
      + `${it.tag ? `<i>${esc(it.tag)}</i>` : ''}${it.link || ''}</div>${it.means ? `<div class="hq-means">${esc(cap(it.means))}</div>` : ''}`
      + `${it.more ? `<details class="hq-more"><summary>how it is read</summary>${esc(it.more)}</details>` : ''}</div>`;
export const pop = (title, caption, items) => `<div class="hd-pop"><div class="hp-top"><b>${esc(title)}</b>`
    + `${caption ? `<p>${esc(caption)}</p>` : ''}</div>${items.map(item).join('')}</div>`;

// ── the key under «?» ──
const svg = (body, h = 11) => `<svg class="glyph" width="11" height="${h}" viewBox="-5.5 -5.5 11 ${h}">${body}</svg>`;
// the kinds of token a cost went to (vocab.js TOKENS), each drawn in its own class
export const COST_CLS = k => `wk-${k.split('_')[0] + (k.includes('write') ? 'w' : '')}`;

// THE KEY reads by meaning: each row is one glyph, drawn as the page draws it, and in bold WHAT IT MEANS — the reader
// scans for the meaning beside the shape, not for a description of the shape; the small line under it only where the
// meaning alone does not settle it (the author, 2026-10-27: «на ключевое место ты ставишь воду»). One glyph per row.
// The brand dot is no row: it only ever stands beside the word DONE, which says it, and keyed it read as a second PASS.
// A node's look: a swatch drawn by the graph's own rule (gfso.css .kn-*, after graph.js NODE_STYLE), its states named by
// vocab — a cancelled node keeps the quiet bucket's state but is drawn as a tombstone, so it is left out there.
const node = (look, head, bucket, means) => ({glyph: `<i class="kn kn-${look}"></i>`, head,
    means: [bucket && statesIn(bucket).filter(s => s !== 'ABANDONED').map(label).join(' · '), means].filter(Boolean).join(' — ')});
const KEY = [
    {group: 'The graph'},
    {glyph: '<i class="lg-split"></i>', head: 'Split into its parts', means: 'from a node to each of its parts'},
    {glyph: '<i class="lg-dep"></i>', head: 'Uses the result of', means: 'the node using it waits until its producer passes (Dep)'},
    {glyph: '<i class="cy-live on"></i>', head: 'In work', means: 'taken by its holder — a person, an agent, a session of this server — counted in the deck as «N in work»; on a part’s tag, work goes on inside it. Where a node’s parts are taken, the mark is theirs'},
    // one mark, the round count; its accent is a state of it, not a second mark (the author: «почему это две разные и одинаковой иконкой»)
    {glyph: '<span class="kb">3</span>', head: 'Delivery rounds', means: 'from the second on; in the accent while the last one failed'},
    {glyph: '<svg class="glyph" width="22" height="11" viewBox="0 0 22 11"><rect class="tl-exec" x="0" y="3" width="22" height="5" rx="1.5"/><line class="tl-hand" x1="11" x2="11" y1="1" y2="10"/></svg>',
     head: 'Session passed on', means: 'on the timeline: its context reached the budget, a fresh session went on from its note'},
    {glyph: '<span class="cy-fold kf"><span class="tally"><b>12</b><i>parts</i></span></span>', head: 'Parts folded inside', means: 'on a plan too large to read whole: a part\'s own parts. A press on the tag, a double-click on the node (with a mouse) or «Open its N parts ↓» in its panel goes down into the part; Back, Esc or the path above go up. In the accent if any of them asks'},
    {glyph: '<b class="kt">2×</b>', head: 'Double-click', means: 'with a mouse: a node with parts goes down into it · the top of a part goes up · a leaf is framed · the background frames the whole view'},
    {group: 'Verdicts'},
    {glyph: svg('<circle class="mk-pass" cx="0" cy="0" r="3.5"/>'), head: 'PASS', means: 'in a criterion\'s row, on the timeline, on a progress track'},
    {glyph: svg('<path class="mk-fail" d="M-3.5,-3.5l7,7m0,-7l-7,7"/>'), head: 'FAIL'},
    {glyph: '<b class="kt">V</b>', head: "The node's verdict", means: 'pass only when every criterion passes'},
    {glyph: '<b class="kt">⊥</b>', head: 'No value', means: 'not checked yet, checked and undecided, or not kept for that round — a mark\'s hover says which; not a third value'},
    {group: 'The deck'},
    {glyph: '<b class="kt">· N</b>', head: 'Sessions', means: 'beside «at work» only when not one per node — one session may carry a whole part'},
    {glyph: `<span class="wk-cost kc">${TOKENS.map(([k]) => `<i class="${COST_CLS(k)}" style="width:25%"></i>`).join('')}</span>`,
     head: 'Cost split', means: `Models: ${TOKENS.map(([, n]) => n).join(' · ')}, left to right; a segment's hover gives its figures`},
    {glyph: '<b class="kt">$</b>', head: 'Spend', means: 'booked when a session ends; a running one is counted, not priced'},
    {glyph: '<i class="cv cv-done"></i>', head: "A part's state, not a verdict", means: 'a coverage cell: the part responsible for that criterion; the row\'s mark is the root\'s own'},
    {group: 'Nodes'},
    node('done', 'Closed, passed', ''),
    node('busy', 'Taken, not closed', 'busy'),
    node('delivered', 'Handed in, its verdict owed', 'delivered'),
    node('attend', 'Handed over, not taken yet', 'attend'),
    node('pathology', 'Waits on a decision', 'pathology'),
    node('quiet', 'Not handed over yet', 'quiet'),
    node('cancelled', 'Cancelled', '', 'kept for its history'),
    node('contested', 'PASS contested', '', 'its own record contradicts it, or a hand overruled an instrument'),
    node('byhand', 'Closed by hand', '', 'on a person\'s word where the system holds the node and an instrument was to check it; on parts people hold every PASS is by hand and is not marked'),
    {glyph: '<b class="kt">Del</b>', head: 'Its executor', means: 'the one accountable party; it may run many sessions at once'},
];
export const keyPop = () => pop('How to read the page', 'Each mark means one thing in every view.', KEY.map(it => it.group ? it : {...it, key: true}));

// ── LABELS drawn beside a thing ──
export const CELLS = [['done', 'part done'], ['open', 'part open'], ['rework', 'part in rework'], ['shut', 'part closed by FAIL (an old engine)'], ['gone', 'part cancelled']];

// ── the page's frame: index.html names these by `data-hint`, `mountHints()` writes them; the views use `frame()` ──
const FRAME = {
    projects: ['Projects', 'Find a run by its goal, when it ran, where it stands'],
    goal: ['Pose the goal', 'A project is one goal: you state it, the system plans its parts'],
    mine: ['Mine only', 'Dim every node none of your names holds — or only the one chosen beside it'],
    mineName: ['Mine as', 'Which of your names «Mine only» and the red «for …» count show: a view, it signs nothing — a move is signed by the name its role needs'],
    help: ['How to read the page'],
    close: ['Close', 'Esc'],
    grip: ['Drag to resize'],
    fold: ['Fold the deck', 'The open tab pressed again folds it too'],
    unfold: ['Unfold the deck', 'Any tab unfolds it too'],
    dismiss: ['Click to dismiss'],
    deadline: ['Deadline', 'When this part is due — before its parent is'],
    deleteProject: ['Delete this project', 'Offered only for a project that never ran: no model call, nothing spent, no move made in it',
                    'Irreversible — its database goes with its whole history; asks for its name'],
};
export const frame = k => hover(...FRAME[k]);
export const frameText = k => FRAME[k].join('\n');
export function mountHints() {
    document.querySelectorAll('[data-hint]').forEach(e => { e.dataset.tip = frameText(e.dataset.hint); });
    document.getElementById('tb-help').insertAdjacentHTML('beforeend', keyPop());
}
// a deck tab is named by the question it answers: the hover asks it, the tab's name is not said again
export const TAB = {
    'in work': hover('What is in work, by stream', 'From the log: who holds each node and since when'),
    timeline: hover('Which nodes ran when, and at once'),
    progress: hover("How the goal's criteria came to pass"),
    spend: hover('Where the money and session time went', 'By node, by level of the plan, by role and by assignee'),
    models: hover('Who did the work', 'Each model in each role: sessions, what the cost went to, how full its contexts got'),
    events: hover('The log, grouped by node and kind', 'Newest first; a node\'s group opens its trail'),
    resources: hover("What this project's containers take now", 'Memory and CPU by node, disk by volume, read from Docker'),
};

// ── the plan being authored, on the canvas while there is no graph yet (planning.js) ──
export const PLAN = {
    title: 'The plan is being authored',
    starting: 'starting',
    since: t => hover(`Since\t${t}`),
    written: 'The plan',
    when: t => `written ${t}`,
    doc: path => `the document it names: ${path}`,
    goalRest: 'the rest of the goal',
    docs: 'the documents it names, as they stood when the goal was set',
    criteria: 'What the goal is accepted by — agreed before the go',
    runs: c => `runs: ${c}`,
    back: 'back to the graph',
    pending: 'a plan, the go not given',
    pendingTip: 'A plan written beside the goal already standing; no go has taken it yet. Press to read it',
    expect: (e, exact) => `expects${exact ? ' exactly' : ''}: ${e}`,
    parts: n => `It splits into ${n} part${n === 1 ? '' : 's'}`,
    after: ids => `split once ${ids.join(', ')} ${ids.length > 1 ? 'are' : 'is'} accepted`,
    // …the go may run as it stands, the root's checks still decide, a failure there names no part — save where the go refuses it
    open: refused => `Criteria its parts may not secure — ${refused ? '' : 'the go may still be given; '}a failure there will name no part`,
    // …as the authoring said it: a criterion back to an earlier text, a part's deferral refused, a demand dropped
    takenBack: "What its repair changed or gave up while it was written",
    goalCuts: "What a repair cut from the goal's criteria — a note can ask for it back",
    cut: x => `${x.criterion} ${x.after.length ? 'was changed' : 'was removed'}${x.no_longer_checked == null ? '; what is no longer checked was not read' : x.no_longer_checked && `; no longer checked: ${x.no_longer_checked}`}`,
    cutText: x => `before:\n${x.before.join('\n')}\n\nafter:\n${x.after.join('\n') || '(removed)'}\n\n${x.gone.map(g => `${g.line}\n  ${g.said}${g.kept_before ? `; kept before: ${g.kept_before}` : ''}`).join('\n')}`,
    goalKept: "What of the goal was kept against a repair",
    keptText: x => `${x.line}\n${x.why}${x.his_words ? `: «${x.his_words}»` : ''}\n\nthe repair would have left:\n${x.left.join('\n') || '(removed)'}\n\n${x.words ? 'It stays while your words are those it was read under. After any later note of yours, a repair that tries to cut it has it read again over all your words. A note of yours can give it up, sent in the client the plan was asked in' : 'It stays: whether your words ask for it was not settled. A repair that tries to cut it again has it read again, or a note of yours gives it up'}`,
    building: 'The go is given: the project is being built from this plan',
    host: "Its parts will run outside Docker, on the computer gfso serves from",
    answer: 'Its answer:',
    refused: 'The go refuses it as it stands',
    unread: 'A reading of it gave no answer: a go on it will be held',
    notes: 'Notes and their answers',
    undecided: 'What the goal asks that its review left undecided',
    started: 'The command read as the start of the result',
    cannotRun: 'Checks whose text bash refuses',
    beyond: 'Criteria the request does not ask for',
    notRun: 'Its checks were not run before the go',
    atContact: 'Yours to judge on the result',
    go: (refused, unread) => `${refused ? 'The go is refused as it stands; a note is' : unread ? 'A go on it will be held on that; a note on the plan, which has it read again, is' : 'A note or the go is'} given in the client the plan was asked in`,
    rest: n => `${n} more`,
};

// ── resources: what Docker holds for this installation (`GET /api/resources`) ──
export const RES = {
    // a figure Docker gave for some of the containers only is a lower bound, and says of how many
    counted: c => c && c.split('/')[0] !== c.split('/')[1] ? hover(`Counted\t${c} containers`, 'Docker gave no figure for the rest') : '',
    busy: hover('Busy', 'A model call runs in it now'),
    full: name => hover(name),
    unread: 'Docker did not answer: what it gave last is shown, nothing where it never did',
    ofMachine: size => hover(`The machine's memory\t${size}`),
    ages: rows => hover('Read from Docker', rows.map(([k, a]) => `${k}: ${a === 'never' ? 'never' : `at ${a}`}`)),
    older: n => `${n} containers started by an older build carry no project: the counts here leave them out`,
    none: 'No container or volume of this project',
    unserved: 'No reading of Docker: this server does not serve one',
    first: 'No reading of Docker yet',
    failed: (ks, why, at) => `Docker gave no ${ks.join(' or ')} reading at ${at}: ${why}`,
    untried: ks => `No ${ks.join(' or ')} reading taken yet`,
    orphan: size => hover(`Orphans\t${size}`, "Volumes of a project this installation no longer holds"),
    volumes: vs => hover('On disk', vs.map(([role, size]) => `${size} ${role}`)),
    machine: hover("What GFSO's containers take of this machine now", 'Every project of this installation'),
    // a role's container by what it is to a reader (security's names: the door is the project's one way to its model provider)
    role: {door: hover('Model door', "The project's one way out to its model provider: every model call passes it")},
};

// ── the header ──
export const H = {
    // …and the goal as the person gave it, where the root's own words are the client's restatement (INSTRUCTION_AUDIT row 8)
    root: (full, given) => hover(full, given ? ['As given', given] : []),
    // WHERE THE WORK RUNS, said where the person reads the run (row 5): an executor with no container works on this machine
    // …said of the server's computer, true from wherever the page is read (a phone reads it through a front)
    host: hover('Outside Docker', 'The executors run on the computer gfso serves from, not in a container: what they do reaches that computer, and their work stays off your branches'),
    // …the server's own sentences, each a kind of what the copy lacks with its count (hostrepo.py `left_out`)
    notImported: lines => hover("Not in the agents' copy", lines),
    landed: l => l.branch ? hover(`The result, on branch ${l.branch}`, `Of the repository ${l.path}`, `Commit ${l.sha.slice(0, 12)}`, 'Your own branches and working tree are untouched')
        : hover('The result, as files', l.path, 'Your own directory is untouched'),
    // one chip per kind of call on a person: the hover says why it calls and on which nodes; the chip already says how many
    need: (kind, rows) => hover({
        escalated: 'The issuer decides on these', challenged: 'A challenge waits on its issuer', blocked: 'A block waits on its issuer',
        contested: 'A PASS its own record contradicts, or a hand over an instrument', 'closed by hand': 'Closed by a hand, not an instrument',
        stuck: 'Nothing can move', stalled: 'Stalled: the goal is open and nothing has happened',
    }[kind] || 'Your moves, as the engine names them', rows),
    // work past the system: what it is, then where (`pastTheSystem`, header.js)
    // …work the log has no node for, the product's own observation — not a protocol defect (§15.1, §16.9 exc. 11; W13)
    past: rows => hover('Made where no node was taken', "Never refused: counted as work the log has no node for, the system's own observation", rows),
    stuck: 'No actionable node and the root is not DONE',
    stalled: 'Nobody owes a move the engine names, and no one acts on any node — a run that stopped without an end; Events shows its last act',
    // …what a stop does to deadlines is the engine's word (`time_held`): kept off them only where every wait is a machine's —
    // where a person shares the clock it is the wall's, never suspended (§12.2)
    stop: held => hover('Stop the run', 'Nothing new starts: no executor, validator or issuer session', CLOCK.stopped(held),
                        'The sessions running now finish and their signals land'),
    start: held => hover('Start the run again', CLOCK.stood(held)),
    stopping: (by, at, why, working) => hover(`By ${by}\t${at}`, why, `${working.length} still at work; each finishes and its signal lands:`, working),
    stopped: (by, at, why, held) => hover(`By ${by}\t${at}`, why, 'The system starts nothing meanwhile', CLOCK.stopped(held)),
    // …a server's start holds what stood until Start: the engine's own sentence of what waits and what goes on
    waits: (why, working) => hover('Held until Start', why, ...working.length ? ['At work, asked for by a party:', working] : []),
    release: hover('Start', "What is the system's to do here starts by itself again; its sessions spend", "Where every move is people's, nothing starts"),
    reports: rs => pop('Tech reports', 'What the system reported about itself — a check contradicting its contract, a tool that cannot run. '
        + 'A report stops and moves nothing. Newest first.', rs),
    quality: rows => pop('Quality', 'How far the plan and its validation can be trusted, each figure with how far it goes.', rows),
};

// what each quality metric measures, as its row's heading — its code (q_D…) and grade go beside it as the tag; the server
// says the rest (`means`)
export const QUALITY = {q_D: 'Splits that held', q_V: 'Verdicts that held', q_T: 'Criteria that held as issued',
    q_Dep: 'Dependencies foreseen', q_Del: 'Delegations that fit', false_fail_share: 'Over-strict FAILs'};
// how far a figure goes (canon §15: two genuine observables, two proxies with known biases, one weak) — said once, under
// the figures, rather than a bare tag the reader had to know (audit A12)
export const GRADES = {observed: 'Read straight off the log: what it names, observed',
    proxy: 'Stands for what it names, with known biases', weak: 'A weak indication only'};

// ── a run's facts in words ──
// THE KINDS OF SESSION (run.js), one row a kind, in the order the deck lists them: the bar's label, a count of them, who
// ran a node in that kind, what one running now is doing
const K = (name, count, by, doing) => ({name, count, by, doing});
export const KIND = {
    exec:    K('execution',  'execution',   'executed',  'executing'),
    consent: K('consent',    'consent',     'consented', 'reading the contract'),
    val:     K('validation', 'validation',  'validated', 'validating'),
    issuer:  K('issuer',     'issuer turn', 'issued',    "the issuer's turn"),
    plan:    K('planning',   'planning session', 'planned', 'planning'),
};
// a role's sessions counted in words — «46 executions», «9 issuer turns» — so a count needs no line explaining it
export const sessionsOf = (kind, n) => plural(n, KIND[kind]?.count || kind);
// the tree's levels by what they are: the goal (the root), its parts, then parts of parts, one level down each time
export const levelName = d => +d === 0 ? topWord() : +d === 1 ? 'its parts' : `parts, level ${d}`;
export const roundsLine = rs => !rs.length ? '' : plural(rs.length, 'round')
    + (rs.some(r => r.verdict === 'FAIL') ? `, ${rs.filter(r => r.verdict === 'FAIL').length} failed` : '');
// What a node waits on (run.js waits), for every view that says it: "Floor compiler", "its 2 parts", "the executor".
// …the role's holder named beside it: «the issuer» alone read as the person looking (critic, 2026-11-16)
export const waitWords = (w, name, who = '') => !w ? '—' : w.deps.length ? w.deps.map(name).join(', ')
    : w.parts.length ? `its ${plural(w.parts.length, 'open part')}` : w.owes ? `the ${w.owes}${who ? ` (${who})` : ''}` : '—';
// What a FAIL named (run.js failedOf): the node's own criteria, and the bare Dep edges an older engine validated — in one
// line, or one criterion a row for a tip (names carry commas of their own, and joined they read as more)
export const EDGE_NOTE = 'a Dep edge with no check, validated by an older engine — no criterion now';
export const failedWords = ({own, edges}) =>
    [own.join(' · '), edges.length && `${edges.join(', ')}: ${EDGE_NOTE}`].filter(Boolean).join('; ') || 'no criterion named';
// what a verdict failed: one criterion in one line, several marked under a line that counts them («Failed (1): – x» read
// badly; unmarked, the next row read as one more criterion — critic 17)
const failedRows = ({own, edges}) => { const all = [...own, ...edges.map(c => `${c}: ${EDGE_NOTE}`)];
    return all.length === 1 ? [`Failed: ${all[0]}`] : all.length ? [`Failed ${all.length} criteria:`, ...all.map(c => `– ${c}`)] : []; };

// ── the deck's strip ──
// what a node at work is doing: its process's verb, else that verb's kind of session (run.js PROC_KIND), else — no process
// of this server on it — its working state
const DOING = {review_decomposition: 'reviewing the plan', join_whole: 'joining the parts',
    // the system runs the node's pinned checks once before its executor session: no model, no bar on the timeline
    observation: 'observing its place',
    EXECUTING: 'executing', REWORKING: 'reworking', VALIDATING: 'validating'};
export const doing = (verb, kind) => DOING[verb] || KIND[kind]?.doing || verb.replace(/_/g, ' ');
// a bar's round: a session of the round's work or its check; a plan, a consent or an issuer's turn delivered nothing (live critic)
const roundOf = (x, r) => r && (x.kind === 'val' ? `Round ${r.n}: ${r.verdict || 'no verdict yet'}` : x.kind === 'exec' && `Round ${r.n}`);
export const LEAVING = 'Back once more leaves the page';
export const STRIP = {
    live: (name, row) => hover(name, row),
    block: (n, of, direct, through) => hover(`${n} wait on ${of}`, 'None starts until it passes', direct,
        through.length > 0 && [`${through.length} more through them:`, through]),
    onIssuer: n => `${n} wait${n > 1 ? '' : 's'} on the issuer`, sentBack: n => `${n} sent back`,
    issuer: (n, rows) => hover(STRIP.onIssuer(n), rows),
    back: rows => hover(STRIP.sentBack(rows.length), rows, 'Their last round failed'),
    more: rows => hover(`${rows.length} more in work`, rows),
    // taken in the log with no process of this server on it: who holds it and since when — the page cannot know more
    held: (holder, word, at) => `${word}${holder ? ` by ${holder}` : ''}${at ? `, since ${at}` : ''}`,
    list: hover('In work', 'What the log holds in work, by stream: who holds it and since when'),
    // what the chip does not say: where the session runs and since when — its act is the chip's own words (critic, 2026-11-01:
    // «auto_decompose — a session…» beside «planning» named one act two ways)
    running: (at, model, what) => `${cap(what)}: ${model ? 'a session of this server' : "the server's own step, no model"}, since ${at}`,
    carried: (top, act) => `Carried by the session on ${top}, ${act}`,
    idle: 'In a working state; no process of this server runs it',
    // a role a line: its share of the spend drawn, its sum at the end; sessions in the label (the author: no figures run on
    // after each other with dots)
    spend: (roles, running) => hover('Spend by role', roles.map(([k, p, share]) => meter(sessionsOf(k, p.calls), share,
            money(p.cost, p.procs, p.unpriced))),
        running && `+ ${running} running, booked when ${running > 1 ? 'they end' : 'it ends'}`),
};

// ── the node's panel and reader ──
export const ISSUER_MOVES = "A wait ran out or the rework budget was spent, and the decision is the issuer's: raise the bound (Edit → attempts or deadline) "
    + 'if the forecast was short, change or narrow the criteria (the same Edit, one act) if the plan is wrong, or close it (Cancel — it cascades '
    + "the live subtree). Silence closes it too, by this state's own timeout; it never drifts to a pass.";
// why a criterion has no value at a round (run.js `critAt`, and the panel's reading of the current verdict)
const NO_VALUE = {unchecked: 'not checked yet', unanswered: 'no verdict on this delivery', current: 'not decided at this verdict',
    undecided: 'checked, could not be decided', unrecorded: "not in this verdict's record",
    unkept: "not kept: this round's record names only what failed"};
export const PANEL = {
    refusedSaid: 'a validator reported and the report was REFUSED as ⊥ — ',
    openView: hover('Open as its own view', 'The same graph drawn from this part down, its path above; no new project'),
    // whose name a move signs, as the server will sign it: the holder of the role it needs, among the names you signed in with
    signedAs: name => hover(`Signed as ${name}`, 'The name the role this move needs is held by — yours since you signed in; the page sends none'),
    // the deferral's own reason, as the decomposer recorded it
    splitAfter: why => hover('Its split waits until these parts pass', why || ''),
    escalated: hover('The issuer decides', ISSUER_MOVES),
    contested: hover('Read the verdict', 'Legitimate, and nothing can check it'),
    deadline: () => hover('Deadline', 'Red once it has passed'),
    earlier: hover('An earlier delivery', 'This verdict is about a delivery the current one replaced'),
    refused: note => hover('A later report was refused', note),
    lifted: rows => hover('Lifted', ...rows),
    // a ⊥ says WHY there is no value: the engine's reasons differ, and «not kept» is true only of an old round (critic)
    // …with what the validator found: once a later PASS stands, nothing else shows why this round failed (critic)
    round: (n, v, why, found) => hover(`${v || 'No value'}\tRound ${n}`, !v && cap(NO_VALUE[why]), v !== 'pass' && found),
    full: text => hover(text),
    // …who checks the part is its issuer's choice, the signature theirs either way (§10.2; the author, 11-20, via engineering)
    appoint: 'Checked by',
    someoneElse: 'someone else, by name…',
    splitDenied: (c, parts) => `Passed over ${parts.join(', ')} not holding on ${c}: the split's denial, to its decomposer`,
    askName: 'Who checks it? Their name, as they sign',
    byIssuer: who => `${who}, its issuer`,
    // …the records of others where the checker was appointed: evidence beside its record, never the verdict (§10.2)
    besideWord: 'Beside it:',
    whileFailing: 'unmapped while failing',
    beside: hover('Recorded by someone other than the appointed checker', 'It stands beside the verdict, never for it'),
    // …the system's validator is a model run: which one, as its record says on a closed node, and on an open one the project's
    // registered validator's, else the server's «by default» — the call that starts it may name another (the author, 11-24:
    // «у нас системный валидатор это конкретная модель»)
    byValidator: (model, byDefault) => model ? `the validator, ${model}${byDefault ? ' by default' : ''}` : 'the validator',
    byApart: 'anyone but the executor',
    byHand: who => `${who}, by hand`,
    bySelf: who => `${who}, the executor itself`,
    scopeTop: (who, at) => `Held solo, in ${who}'s own chat (handed out from ${at}); its verdict is the person's`,
    passed: {pending: 'pass, not signed', earlier: 'pass, earlier delivery', report: 'pass in the report'},
    reportOf: vr => vr.by_hand ? 'The check as recorded' : vr.provenance === 'instrument' ? "The validator's report" : 'The report',
    reportIs: {pending: (what, who) => `${what}; the signature${who ? ` of ${who}` : ''} is pending.`,
               earlier: what => `${what} is on an earlier delivery; this one is not checked yet.`,
               report: (what, who, signed) => `${what}, not a signature${signed ? ': what was signed is in History' : ''}.`},
    signedRounds: n => n > 1 ? 'earlier rounds, signed' : 'earlier round, signed',
    signYours: v => `The validator observed this delivery: ${v}, each criterion under Verdict. The verdict is yours — sign it below`,
    model: id => hover(id),
    signed: hover('Who signed it'),
    // the L2 review's way out, said under its findings (a label: it is needed exactly when the review fails)
    // …a FORM defect of the split is its decomposer's to repair (§9.7, audit 12-01 W11): never by lowering the parent's
    // criteria it names, which is the false-close shape; a packet at fault is a CHALLENGE to its issuer (§11.5)
    twoWays: "Ways out, the split's: DECOMPOSE again — map the criterion this names, add a part, or tighten a part's criteria "
        + "(the fix retires this verdict — run the review again after it); enter it in the split's register only where it is an "
        + 'uncertain event; CHALLENGE the issuer where the criterion itself is at fault; or record why a finding is wrong '
        + '(<code>dispute_finding</code>).',
    probe: bhs => hover('What it checks', bhs),
};

// ── the views' own tips ── the heading carries what is looked for — the verdict and its count, the cost, the time —
// and the rows under it say where and why (the author, 2026-10-27: «ни одна цифра не должна быть в помойке»)
// …the heading's count beside its signal says the count alone: «PASS 16/16 pass» said pass twice (audit B15)
const passing = (m, total) => `${m.atMost ? '≤ ' : ''}${m.k}/${total}`;
// when a piece of work ran: to the minute, or to the second where it took less than one («13:53–13:53» for 25 s)
const span = s => { const f = s.end - s.start < 60e3 && !s.open ? hms : hm; return `${f(s.start)}–${s.open ? 'now' : f(s.end)}`; };
export const TIP = {
    // a node on the graph: what the drawing does not say — its full name, who holds it, what it waits on, its rounds
    // an arrow's meaning: a split's (a part of) or a dependency's (waits on); drawn between folds, it stands for their parts'
    edge: (type, from, to, inner) => card(type === 'parent-child' ? `${to} is a part of ${from}` : `${to} waits on ${from}`,
        [type !== 'parent-child' && 'It starts once that one has passed', inner && 'Between parts folded into these nodes']),
    node: (t, name, badge, waits, rs, criteria, failing, sentBack) => card(name || '',
        [rs.length && roundsLine(rs), failing && `Failing: ${failing}`,
         Array.isArray(waits) ? waits.length === 1 ? `Waits on ${waits[0]}` : [`Waits on ${waits.length}:`, waits.map(n => `– ${n}`)] : waits && `Waits on ${waits}`,
         criteria && (criteria === 1 ? '1 criterion' : `${criteria} criteria`), t.assignee && `Del: ${agentName(t.assignee)}`,
         sentBack.length && ['Sent back inside:', sentBack.map(n => `– ${n}`)]], badge),
    // ONE SESSION of a stretch passed on from session to session — its own piece of the bar between the cuts, saying itself:
    // its time, cost, tokens, round, and, where it passed its work on («passed on», never «handed over», the key's word for
    // a node offered), how full its context stood then and the budget it ran under, both on the one scale of its model's
    // window (the author, 2026-10-31: «есть точка бюджета есть фактическая остановка и все это относительно полного
    // доступного контекста»; «вместо того чтобы показывать инфу на самом исполнении, она отображается между ними»)
    // …and the whole stretch it is part of in one line (`x`): its total no longer has a piece of its own (critic 17); a
    // validation's piece keeps the round's verdict and what failed, its own result
    session: (m, x, p, r, f, name, who) => card(`${cap(KIND[m.kind].name)}, ${dur(m.end - m.start)}${m.cost ? `\t${usd(m.cost)}` : ''}`, [
        name, span(m), m.tokens && `${tok(m.tokens)} tokens`, who,
        roundOf(m, r), m.kind === 'val' && f && failedRows(f),
        m.resumed && 'Continued the session before it',
        // ONE meter on the window's scale: where it stopped filled, its budget a mark on the same line — two near-empty
        // meters side by side read 114k against 50k as 30k against 50k (audit B14)
        ...(!m.handover ? [] : m.peak && m.window ? [`Passed on, of the ${tok(m.window)} window:`,
            m.budget ? meterAt('stopped at', m.peak / m.window, tok(m.peak), m.budget / m.window) : meter('stopped at', m.peak / m.window, tok(m.peak)),
            m.budget ? `Its budget, the mark: ${tok(m.budget)}` : 'Its budget not recorded (an older build)']
            : ['Passed on, its context not recorded']),
        `Session ${p + 1} of ${x.members.length} in a stretch of ${dur(x.end - x.start)}${x.cost ? `, ${usd(x.cost)}` : ''}`,
        m.priced === false && 'No cost recorded for this call']),
    // a stretch of work on the timeline
    // …its row's name only where that row's label is off the screen (a phone's deck scrolled sideways — critic 8)
    // …ITS OWN only: a node's sessions read the same line after line — one executor's long id, a round's verdict and its
    // failed criteria on every session of that round (the author, 2026-10-31: «на сессиях внутри ноды на таймлайне все еще
    // пишется одно и тоже. в неудобно читаемом виде»). A session says when, how long, what it cost and took, which round
    // it worked; the verdict and what failed are the validation's own result and the round's mark's; who ran it only where
    // the node had more than one (`who`, timeline.js), without the project's name every id carries.
    bar: (x, r, f, name, who) => card(`${cap(KIND[x.kind].name)}, ${dur(x.end - x.start)}${x.cost ? `\t${usd(x.cost)}` : ''}`, [
        name, span(x), x.tokens && `${tok(x.tokens)} tokens`, who,
        roundOf(x, r), x.kind === 'val' && f && failedRows(f),
        x.parts > 1 && [`${x.parts} processes, ${dur(x.busy)} busy`, x.kind === 'val' ? 'the validator works in batches of probes'
            : [x.continued && `${x.continued} continued ${x.continued > 1 ? 'their' : 'its'} session`, x.retried > 0 && `${x.retried} retried`]
                .filter(Boolean).join(', ')].filter(Boolean).join(': '),
        x.priced === false && 'No cost recorded for this call']),
    // a verdict's mark, on the timeline or a progress track
    verdict: (signal, r, t, f, m, total, name) => card(`${signal}${m ? `\t${passing(m, total)}` : ''}`, [
        name, `${r ? `Round ${r.n}, ` : ''}${hm(t)}`, failedRows(f)]),
    cell: (name, also) => hover(name, also),
    // what is inside, before going in: the figures the parts ask with (the author, 11-15: a mark that lights and says nothing is noise)
    fold: rows => hover('Go into this part', 'Draws it from here down, its path above; Back, Esc or the path go up', ...rows),
    pathWhole: hover('The whole graph', 'This view draws one part of the graph from its level down; the same graph and log'),
    waits: names => hover(`Waits on ${names.length}`, names.map(n => `– ${n}`)),
    // a ⊥ standing alone: which absence it is
    noValue: why => hover('No value', cap(NO_VALUE[why])),
    // a role's part of a row in spend: itself alone — its figure, its share of the row, its sessions, time and tokens
    // …the heading's figure is the chart's measure (`says`), never said again below it
    // …a count of sessions heads the part where the chart counts sessions: «Execution | 17 executions» said the kind twice
    part: (k, figure, share, p, says) => hover(says === 'calls' ? cap(sessionsOf(k, p.calls)) : `${cap(KIND[k]?.name || k)}\t${figure}`, meter('of the row', share),
        says !== 'calls' && sessionsOf(k, p.calls), says !== 'busy' && `${dur(p.busy)} busy`, p.tokens && `${tok(p.tokens)} tokens`),
    // a row's whole split, on its figure: a part too thin to hit still has its line here (critic 8's findability, CQ2)
    split: parts => hover('By role', parts.map(([k, figure, share]) => meter(cap(KIND[k]?.name || k), share, figure))),
    unpriced: hover('Unpriced', 'Sessions that spent tokens with no cost recorded — a cut stream among them', 'The sums are of what was priced'),
    system: hover('The system', 'Sessions no assignee ran: the planning and the issuer turns the system takes itself'),
    where: why => hover(why),
};

// ── the models tab ──
export const MODELS = {
    sessions: hover('Sessions', 'Each with a context of its own; one resumed in its conversation counts once'),
    cost: hover('Cost split', `By kind of token: ${TOKENS.map(([, n]) => n).join(' · ')}, left to right`,
        `Priced by Anthropic's structure, each kind weighed against input: ${TOKENS.slice(1, 3).map(([, n, p]) => `${n} ×${p}`).join(', ')}`,
        `cache written ${Object.entries(WRITES).map(([p, n]) => `×${p} for the ${n}`).join(' or ')}: each row at the one its sessions price at`, 'Another provider\'s rows are not split'),

    part: (kind, cost, share, tokens, note) => hover(`${cap(kind)}\t${cost}`, meter('of the row', share), `${tokens} tokens`, note),
    // which cache's price a row's writes were weighed at, or that its sessions do not tell
    write: w => w ? `The ${WRITES[w]}, ×${w} input` : 'Which cache it was, its sessions do not tell: weighed at the 1-hour price',
    // the part of a row's cost the split does not price: its share, and why
    rest: (share, s) => hover('Not split', meter('of the row', share), MODELS.covers(s)),
    id: id => hover(id),
    window: hover('The model\'s context window'),
    fill: hover('Context filled', "Each session's fullest turn against its model's window: the dark bar the median session, the light one the fullest"),
    // a session resumed in its own conversation is ONE session, however many processes the CLI ran it in (engineering, the
    // author 2026-10-27: «чем это не обычные сессии? почему отдельный счёт?») — the processes are a hover at most
    processes: n => hover(`Run in ${n} processes`, 'A session resumed in its own conversation is one session'),
    handed: n => hover(`Passed on ${plural(n, 'time')}`, 'Its context reached the budget: it wrote a note, and a fresh session went on from it'),
    moved: hover("Attempts an account's limit refused", "The call ran again on the provider's next credential", 'Not counted as sessions above'),
    ends: hover('Worked, gave no answer', "A cut session's tokens are its turns' own, its price unknown", 'One out of turns is taken up by the next round'),
    turns: (turned, calls) => hover(`Turns recorded\t${turned}/${calls} sessions`, 'The rest were recorded before turns were kept'),
    unpriced: hover('Unpriced', 'Sessions that spent tokens with no cost recorded — a cut stream among them', 'The share is of what was priced'),
    unrecorded: hover('Not recorded', 'Kept only for sessions run on a build that records it'),
    // the cost split: what each kind of token cost, and how many; or why it cannot be split
    split: (why, parts) => hover('Not split', why, parts.map(([k, n]) => `${cap(k)}: ${n} tokens`)),
    unsplit: 'Its cache read and written were recorded as one sum',
    foreign: "Its provider's prices are not known here",
    // why a split does not cover its row, each cause counted apart — none is said that the row does not have
    covers: s => [`The split prices ${plural(s.sessions, 'session')} by ${s.sessions > 1 ? 'their' : 'its'} own tokens`,
        s.resumedOut && `${plural(s.resumedOut, 'resumed round')} booked the whole conversation's cost (recorded before the fix): the round before counted twice`,
        s.out - s.resumedOut && `${plural(s.out - s.resumedOut, 'session')} not priced by ${s.out - s.resumedOut > 1 ? 'their' : 'its'} own tokens`,
        s.unweighed && `${plural(s.unweighed, 'session')} not split: recorded without the cache kept apart, without tokens, or unpriced`],
    // each part of the context bar says itself, in the cost split's form: what was hovered and its figure, its share as a
    // filled line — the median session's peak (the dark part) or the fullest session's (the light one)
    fillOf: (which, [share, at], w, n, calls) => hover(`${which === 'median' ? 'Median session' : 'Fullest session'}${at ? `\t${at}` : ''}`,
        meter(w ? `of ${w} window` : 'of its window', share), n < calls && `Recorded for ${n}/${calls} sessions`),
};
