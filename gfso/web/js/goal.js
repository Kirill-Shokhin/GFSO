// The goal constructor: THIS tab's project's one goal, stated whole — its contract, and whether the system
// plans it. A slide-over from the left; nothing is sent until one of its two buttons. What the engine owns it
// READS: admission (`/api/admission`, the ladder every ASSIGN runs).
import {$, esc} from './dom.js';
import {GOAL, post, refusal} from './api.js';
import {S, begun, signsAs} from './state.js';
import {notice, askInPage, act, askProjectName, NO_ANSWER} from './overlays.js';
import {PLAN_COST} from './vocab.js';
import {critRow, readCrits, pairRow, listRow, readPairs, readList, iso, suggest} from './forms.js';
import {rootOf} from './tree.js';
import {answered, refusedBy} from './acts.js';

const root = () => rootOf(S.tasks);
const panel = () => $('goal-panel');
const say = text => { $('gp-out').innerHTML = text ? `<div class="gp-say">${esc(text)}</div>` : ''; };

// one goal is one project (one root): the button poses a project's goal while it has none; with one posed, a new project
// is the projects list's own «+ new project» — a second one here was a duplicate on the main page (the author, 2026-10-27)
// …and a link to a project not there yet offers no paid plan: stating a goal in a new project is the `goal` address's (critic)
// …a move like any other: not offered to a browser that signs as no one (critic)
// …nor beside a written plan waiting on its go: a second goal posed here would compete with it (critic)
export const labelGoalButton = () => { $('btn-goal').hidden = begun() || !!S.plan?.goal || (!!S.missing && !GOAL) || !signsAs().length; };

// ONE PROJECT HOLDS ONE GOAL: with a root here, a new goal means a new project — the tab goes there first,
// so the form always states the goal of the project it stands in.
export function openGoal() {
    if (root()) {
        notice('This project holds its goal, and a project holds one: name a new project — its goal is stated there.');
        return askProjectName({goal: 1});
    }
    // …stated as the session's own name: a goal names no node whose role would pick another (signin.py)
    $('gp-project').innerHTML = `<p class="gp-note">The goal of <b>${esc(S.project || 'the active project')}</b>, stated as <b>${esc(S.me?.name || '')}</b>.</p>`;
    panel().hidden = false;
    $('gp-title').focus();
    check();
}
export const closeGoal = () => { panel().hidden = true; };
// ── the contract's rows ──
export const addCrit = c => { critRow($('gp-crits'), c, {rowCls: c ? ' ai-suggested' : ''}); check(); };
export const addScope = () => listRow($('gp-scope'), 'what the goal leaves out…');
export const addRisk = () => { pairRow($('gp-risks'), '', '', {ph: ['risk event', 'why it is accepted']}); };
export async function suggestCrits() {
    const cs = await suggest($('gp-suggest'), $('gp-desc').value.trim());
    if (!cs) return say('Write the description first — criteria are suggested from it.');
    cs.forEach(c => addCrit(c));
}

// What admission would refuse of the goal as written — asked of the engine as the form changes; the hand-made
// path stays shut while it answers anything.
let asked = 0, soon;
export const recheck = () => (clearTimeout(soon), soon = setTimeout(check, 300));
export async function check() {
    const n = ++asked;
    const r = await post('/api/admission', {name: $('gp-title').value, description: $('gp-desc').value,
                                             criteria: readCrits($('gp-crits'))}).then(x => x.ok ? x.json() : null).catch(() => null);
    if (n !== asked) return;                              // a later edit asked again
    const no = r ? r.defects.join(' · ') : '';
    $('gp-create').disabled = !!no;
    $('gp-why').textContent = no || (r ? '' : "the engine's admission check is not reachable here — the server will say what it refuses");
}

// The statement as the form holds it, or the first thing missing from it.
function read() {
    const v = {name: $('gp-title').value.trim(), description: $('gp-desc').value.trim(), criteria: readCrits($('gp-crits')),
               scope: readList($('gp-scope')), accepted_risks: readPairs($('gp-risks'), ['item', 'justification'], false),
               assignee: $('gp-assignee').value.trim(), deadline: iso($('gp-deadline').value)};
    v.error = !v.description ? ['gp-desc', 'Describe the task first — a node is its contract, and this is its goal.'] : null;
    return v;
}
// The planner takes the statement as text — everything the form holds, so nothing typed is dropped.
const asText = v => [v.name, v.description,
    v.criteria.length && 'Criteria:\n' + v.criteria.map(c => `- ${c.name}: ${c.description}`
        + c.check.map(p => `\n  check: ${p.behaviour} — ` + (p.procedure && !p.command ? `in words: ${p.procedure}` : `\`${p.command}\` → ${p.expect || (p.exact ? '' : 'exit 0')}`)).join('')).join('\n'),
    v.scope.length && 'Out of scope:\n' + v.scope.map(s => `- ${s}`).join('\n'),
    v.accepted_risks.length && 'Accepted risks:\n' + v.accepted_risks.map(r => `- ${r.item}${r.justification ? ' — ' + r.justification : ''}`).join('\n'),
].filter(Boolean).join('\n\n');

// create_task | auto_decompose on this tab's project. The engine's refusals are written for people, so they are
// shown as they come. No `assignee` typed, none is sent: who holds the goal
// is then the engine's to say, by whose the plan is (§10.4; tools_llm `_the_goals_holder`).
async function submit(plan) {
    const v = read();
    if (v.error) { say(v.error[1]); return $(v.error[0]).focus(); }
    if (plan && !(await askInPage('Create the goal and let the system plan it (search↔audit → verified subtree)? ' + PLAN_COST))) return;
    say('');
    // the goal's issuer is who states it (§15.2): the page's session, as the door signs it — no name sent
    const who = v.assignee ? {assignee: v.assignee} : {}, done = () => { closeGoal(); S.reload(); };
    if (!plan) {
        return act(post('/api/run/create_task', {spec: {name: v.name, description: v.description,
            criteria: v.criteria, scope: v.scope, accepted_risks: v.accepted_risks}, deadline: v.deadline, ...who}), {to: say, ok: done});
    }
    // A plan runs for minutes and the server keeps running it whoever waits: a quick answer is a refusal and is
    // shown here; a slow one is a run, followed in the deck.
    // …and one past its call runs on in the server (`writing`): its refusal is told when it ends, read by its handle
    const run = post('/api/run/auto_decompose', {request: asText(v), ...who})
        .then(async r => [await refusal(r.clone()), await r.json().catch(() => ({}))], () => [NO_ANSWER, {}]);
    const late = async ([n, d]) => (n = n || refusedBy(await answered(d)))
        ? notice(`The plan was refused: ${n}`, 'bad') : S.reload();
    const quick = await Promise.race([run, new Promise(ok => setTimeout(() => ok(null), 5000))]);
    if (quick?.[0]) return say(quick[0]);
    if (quick === null) run.then(late); else late(quick);
    done();
}
export const createGoal = () => submit(false);
export const planGoal = () => submit(true);
