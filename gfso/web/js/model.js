// THE PAGE'S MODEL, READ: the graph and its tasks, the frontier the engine names, and the run built from the log and
// the ledger. Each read writes S (state.js) and draws nothing; the views render what S holds, and main.js orders the
// reads and the drawings.
import {S, procs, minePerformer, begun, inView, viewNodes, viewTree} from './state.js';
import {api, getJSON, post, bounded, FOCUS, singleFlight} from './api.js';
import {buildRun, busyNow} from './run.js';
import {contested, isVerdict, terminal} from './vocab.js';
import {isRoot} from './tree.js';

// A STATE THE FEED PUSHED WHILE A READ WAS OUT outlives that read: the read may have left before the transition and come
// back after it — a node BLOCKED at 05:21:20 read EXECUTING for three minutes (a live row). The feed is the order of events.
const heard = new Map();
let reading = 0;
export const hear = (id, state) => { if (reading) heard.set(id, state); };

// The graph and its tasks. A REFUSAL HAS TO REACH THE PERSON: a mistyped `?project=` is a 404, not an empty canvas under
// their project's name (the header says it) — false then, and the graph keeps its last read.
export async function loadGraph() {
    reading++;
    try { return await readGraph(); } finally { if (!--reading) heard.clear(); }
}
// THE PLAN WRITTEN FOR THIS PROJECT (`GET /api/plan`, {} when none): before the go the person read it only in the
// client's words, and a dropped criterion went unsaid (INSTRUCTION_AUDIT row 1); read with a goal standing too — a plan
// for the next go stood invisible there (critic). Asked beside the graph's reads: asked after them, it waited on their
// answer for nothing (0.6 s, engineering's load). With a goal standing only the header shows it, so the header waits on
// it (`planned`), not the graph: awaited here, the graph's drawing waited ~300 ms on a 20 ms read queued behind the
// server's others (engineering, 12-09)
let planRead = Promise.resolve();
export const planned = () => planRead;
async function readGraph() {
    // …only the latest read's answer is kept: an older one landing after it would put back the plan it replaced (critic)
    const r = planRead = getJSON('/api/plan').catch(() => ({})).then(p => { if (planRead === r) S.plan = p; });
    const [gr, tr] = await Promise.all([api('/api/graph?next=0', bounded()), api('/api/tasks?summary=1', bounded())]);
    if (gr.status === 404) {
        S.missing = (await gr.json().catch(() => ({}))).detail || 'no such project';
        S.tasks = [];
        return false;
    }
    const g = await gr.json(), tasks = await tr.json();
    for (const [id, state] of heard) for (const x of [...tasks, ...g.nodes]) if (x.id === id) x.state = state;
    S.tasks = tasks;
    S.graph = g;
    S.missing = '';
    if (!tasks.some(isRoot)) await planRead;     // …with none, the plan is the page (planning.js)
    // HOW THE DONES REST: an instrument's proof and a signature are not one kind of green (§15.7)
    S.closures = g.nodes.filter(n => n.closure && (n.closure.by_hand || contested(n.closure))).map(n => ({id: n.id, ...n.closure}));
    return true;
}

// The system's reports about itself and the plan's quality metrics: reads, kept in S until the next one answers.
// THE FIRST LOAD ASKS THE HEADER'S READS WITH THE GRAPH'S: asked once the graph was read, their answer waited for the graph's
// drawing (~370 ms cold) on the first paint's path (engineering, 12-09: cold 1.17 s, the frontier asked when the graph
// appeared). Each early answer is taken once, by the first read that wants it; a later read asks again.
const early = {};
export const askHeaderEarly = () => { early.frontier = post('/api/run/next_steps', {}, bounded());
    early.reports = post('/api/run/tech_reports', {}, bounded()); };
const answer = (k, ask) => { const a = early[k] || ask(); early[k] = null; return a; };
export async function loadReports() {
    const r = answer('reports', () => post('/api/run/tech_reports', {}, bounded()));
    try { S.reports = S.tasks.length ? (await (await r).json()).reports || [] : []; }
    catch (e) { /* a read: the last answer stands */ }
    // what the system's own records say of a run, where a run's end is read: a session that hid where it went cannot hide that
    // it did (SECURITY.md). A server before this read says nothing.
    if (S.runState?.state === 'stopped' || S.tasks.some(t => !t.parent_id && terminal(t.state)))
        try { S.recordsSay = (await getJSON('/api/records_say')).said || []; } catch (e) { /* the last answer stands */ }
}
export async function loadMetrics() { try { S.metrics = await getJSON('/api/metrics'); } catch (e) { /* the last numbers stand */ } }

// WHAT THE ENGINE SAYS IS OWED: each step names who performs it (`performed_by`), and a step is this page's where that is a
// name it signs as (whoami) — one read for every name the person owns, none of them sent as the asker. The
// answer is S.frontier, null when it was not asked or did not answer — the chips from the graph still stand then.
export async function loadFrontier() {
    const mySteps = new Map();       // node → the steps next_steps names as this person's, with their directives
    // the last answer stands while this one is out: a header drawn in the gap read the system's move as a person's (critic)
    const asked = answer('frontier', () => post('/api/run/next_steps', {}, bounded()));
    if (!begun()) S.frontier = null;
    else try {
        const r = await asked;
        if (!r.ok) throw r.status;
        const f = await r.json();
        // …anyone's step (no performer named) is the page's only where it signs as someone at all
        for (const x of f.steps || []) x.mine = minePerformer(x.performed_by);
        // the nodes where the move is this page's person's, with the move: their panel keeps that move under a mode (panel.js)
        (f.steps || []).filter(x => x.mine).forEach(x => mySteps.set(x.task_id, [...(mySteps.get(x.task_id) || []), x]));
        S.runState = f.run;
        // the engine's Dep waits (run.js) — from an answer that lists steps or carries `waiting` (every answer does since
        // 9853468; before it, one with nothing actionable held the other kinds alone and a Dep wait vanished); only the
        // `dependency` kind, whose `waits_on` are node ids — the others' are sentences
        S.waiting = (f.steps || []).length || f.waiting ? new Map((f.waiting || []).filter(w => w.kind === 'dependency')
            .map(w => [w.task_id, [...(w.waits_on || [])]])) : null;
        // …and each node's step as the engine names it: whose move it is (run.js `owes`)
        S.steps = new Map((f.steps || []).filter(x => x.task_id).map(x => [x.task_id, x]));
        // …and a verdict arriving by itself is the validator's, in the engine's kind: it read «waits on the issuer» under AUTO (critic)
        for (const w of f.waiting || []) if (w.kind === 'validator' && !S.steps.has(w.task_id)) S.steps.set(w.task_id, {task_id: w.task_id, role: 'validator'});
        S.frontier = f;
    } catch (e) { S.frontier = null; }   // the frontier is a read: not heard is said as not heard
    // the panel keeps its moves on these only (panel.js): what the ENGINE says is this person's move — a state chip is
    // a call to look, and under AUTO the engine refuses a person's Cancel or Edit on an escalated root (critic)
    S.mySteps = mySteps;
}

// THE RUN: the log, the ledger and the narration, read and built into one model (run.js) — S.run, null when the read
// failed. What was read last is kept, so the run is rebuilt from it with nothing read (`rebuildRun`).
let read = null;
const verdicts = {};
// THE LEDGER'S CALLS ONE BY ONE are read only for a view that draws them — Spend, Models, Progress, the timeline — once one
// is shown (`askCalls`): the deck's sum and the header's stall read the server's sum of them (`loadUsageSum`), ~340 B
// against ~2 MB a load (engineering, 12-08; the author: «ранее загрузка была сотни мс … для всей страницы»). Kept apart
// from the log's read, so a read of either never loses the other's; a failed read is asked again with the next read of
// the run, never at once (critics ×2: a list thrown away left a view blank, a retry on failure looped 500 times a second).
const calls = {want: false, list: null};
const readCalls = singleFlight(async () => {
    try { calls.list = (await getJSON('/api/usage?detail=true')).calls_detail || []; S.callsRead = true; rebuildRun(); return true; }
    catch (e) { return false; } });
// …true when a first read of them came: the view drawing them is drawn again
export const askCalls = () => { if (calls.want) return Promise.resolve(false); calls.want = true; return readCalls(); };
export async function loadRun() {
    try {
        const [audit, pl] = await Promise.all([getJSON('/api/audit'), getJSON('/api/pipeline?limit=2000'), calls.want && readCalls()]);
        S.pipeline = pl;
        await currentVerdicts(audit);
        read = {audit};
        rebuildRun();
    } catch (e) { /* the last read stands: without it the strip told what runs from the states alone, «at work» beside Stopped */ }
}
// THE SUM OF THE LEDGER, the server's (`usage(summary)`, its rule run.js's): the project's, or the part's in a part's view;
// a view of «N closed» has none of its own (the server sums a whole subtree) and the deck sums the calls there
// …the project's too (`S.usageAll`), for the header's stall, which is the project's; an answer for a view left is dropped
// (critic: a project's sum answering after a part's stood in the part)
const sumOf = at => post('/api/run/usage', {summary: true, ...at ? {root_id: at} : {}}, bounded()).then(r => r.json());
export async function loadUsageSum() {
    const at = FOCUS;
    if (at.startsWith('closed:')) { S.usageSum = null; await askCalls(); return; }   // …so its sum is the calls'
    try { const [own, all] = await Promise.all([sumOf(at), at ? sumOf('') : null]);
        if (at !== FOCUS) return;
        S.usageSum = own; S.usageAll = all || own; }
    // …the last sum stands; with none, the calls are read and summed here (critic: the money and its tabs were gone)
    catch (e) { if (!S.usageSum) await askCalls(); }
}
// THE GRAPH'S MARKS BEFORE THE WHOLE LOG, from its digest (`/api/audit?digest=1`: each node's rounds, its last state entry,
// its first offer again — a tenth of the log): the whole log, the ledger, the narration and the verdicts, ten times the
// bytes, came before the first frame (the author, 12-05: «по факту в пине мгновенно, у тебя все еще хреново»). It is the
// graph's alone (`S.glance`): the deck, the header and the panel drawn from it said wrong figures (critics ×2) — they wait
// for the whole read, `S.run`, as before.
// …asked at the load's start, before the graph (`askGlance`), and built over what the page holds when asked to: built once
// when it came, it kept the page's own Dep edges for the engine's waits the frontier brought after (critic: 35 waits wrong
// on the development graph) — `rebuildRun` builds it again until the whole log comes
let digest = null;
export const askGlance = () => digest ??= getJSON('/api/audit?digest=1').catch(() => null);
const buildGlance = audit => buildRun({nodes: S.graph.nodes, edges: S.graph.edges, tasks: S.tasks, audit, calls: [], procs: procs(),
    pipeline: [], verdicts: {}, waiting: S.waiting, steps: S.steps, auto: S.graph.mode?.mode === 'auto', mode: S.graph.mode});
let glanced = null;
export async function glanceRun() { glanced = await askGlance(); if (!read && glanced) S.glance = buildGlance(glanced); }
// TWO RUNS, two jobs. `S.run` is the PROJECT's — its log, its waits across any border, its stall, its depths: the facts
// every view states (a run built over a part lost past rounds' records, outside waits, the stall and the holders' depths
// — critic, f3dda06). `S.viewRun` is the PART's, in a view of one part: its own tree, log and sessions, for the figures
// the deck's tabs and sum give (spend, models, progress, timeline) — its log keeps the whole log's positions, which a
// verdict's history counts in.
export const rebuildRun = () => { if (!read) { if (glanced) S.glance = buildGlance(glanced); return; }
    S.glance = null;
    const common = {pipeline: S.pipeline, verdicts, waiting: S.waiting, steps: S.steps,
                    auto: S.graph.mode?.mode === 'auto', mode: S.graph.mode};
    S.run = buildRun({nodes: S.graph.nodes, edges: S.graph.edges, tasks: S.tasks, ...read, calls: calls.list || [], procs: procs(), ...common});
    const mine = id => inView(id);
    S.viewRun = !FOCUS ? S.run : buildRun({nodes: viewNodes(), edges: S.graph.edges.filter(e => mine(e.target)),   // …a part's node keeps what it waits on beyond the part
        tasks: viewTree(), audit: read.audit.map((a, pos) => ({...a, pos})).filter(a => mine(a.task_id)),
        calls: (calls.list || []).filter(c => c.node_id && mine(c.node_id)), procs: procs().filter(w => w.task_id && mine(w.task_id)), ...common});
    if (S.viewRun !== S.run) S.viewRun.name = S.run.name; };   // …a node beyond the part is named as the project names it
// something runs, so the run's ages and open bars grow with time alone
export const runIsOpen = () => !!read && busyNow(procs(), S.run?.sessions);

// Each node's CURRENT verdict per criterion — the log keeps only what a FAIL named, and an undecidable
// criterion is ⊥, not pass. Re-read only for a node whose verdicts changed since the last read.
async function currentVerdicts(audit) {
    const seen = {};
    for (const a of audit) if (isVerdict(a)) seen[a.task_id] = (seen[a.task_id] || 0) + 1;
    const ids = Object.keys(seen).filter(id => verdicts[id]?.n !== seen[id]);
    if (!ids.length) return;
    try {
        const r = await post('/api/verdicts', ids, bounded());
        if (r.ok) for (const [id, v] of Object.entries(await r.json())) verdicts[id] = {n: seen[id], ...v};
    } catch (e) { /* the log's reading stands */ }
}
