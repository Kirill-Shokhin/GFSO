// Projects: the list a person finds a run in — what each one was (its goal), when it ran, where its root
// stands, what it cost — and how a new one comes into being: by name, in the URL, made by its first
// creating verb. Everything here is read from the files on disk by the server: listing a project never
// builds its engine, so a look sets nothing running.
import {$, esc, coded, morph, tally} from './dom.js';
import {TIP} from './hints.js';
import {PROJECT, getJSON, api, leave, post, bounded} from './api.js';
import {S, procs, signsAs, lift} from './state.js';
import {notice, askInPage, act} from './overlays.js';
import {modelName, goalWord, terminal} from './vocab.js';
import {hm, dayLong, usd, clockAt} from './fmt.js';
import {readResources, machine, ofProject, whileShown, onReading} from './resources.js';
import {connectWS} from './live.js';

// How many pieces of long work each project has running, from the one registry the server keeps.
export const busyByProject = () => S.inflight.reduce((m, w) => (m[w.project] = (m[w.project] || 0) + 1, m), {});

const SHOWN = 40;           // rows before "more": the newest runs are the ones looked for
let all = null, shown = SHOWN;
const panel = () => $('project-panel');
// a new reading redraws the list while it is open, and reads the host switch again: a change made elsewhere on a quiet
// installation has no event of its own (critic: Off stood 16 s over a server turned on)
whileShown(() => { if (!panel().hidden) readHostRuns().then(draw); });

export async function refreshProjects() {
    let d;
    try { d = await getJSON('/api/projects?limit=0'); } catch (e) { return; }   // single-project server
    await readHostRuns();
    S.project = PROJECT;
    all = d.projects.map(n => ({n, t: d.last_active?.[n], ...(d.about?.[n] || {})}));
    $('project-open').textContent = S.project || 'Projects';
    $('project-delete').hidden = !neverRan(all.find(p => p.n === S.project), d.active) || !signsAs().length;   // a move: signed in only
    if (!panel().hidden) draw();
}

// A PROJECT THAT NEVER RAN — no model call, nothing spent — may be deleted, from its own page and never from the list
// (the author, 2026-10-27, through the engineering stream). The server's door is irreversible: the project's database
// goes with its whole history, so its name is typed to confirm; the door itself refuses `default` and the server's
// active project, and says so.
// …and nothing at work on it now: a ledger row is written when a session ENDS, so a goal being planned or a first session
// still running has no cost yet and is not "never ran"; the server's active project is refused by the door, so not offered
// …nor a move of its parties beyond giving the work out: a graph people hold calls no model, and by spend alone a
// 400-node development graph was offered for deletion (the author, 2026-11-13)
const neverRan = (p, active) => !!p && p.n !== 'default' && p.n !== active && !p.cost && !(p.models || []).length
    && !p.moves && !procs().length;
export async function deleteProject() {
    const name = S.project;
    const typed = await askInPage(`Delete the project <b>${esc(name)}</b>? It never ran — no model call, nothing spent. `
        + `Its database goes with its whole history; this cannot be undone. Signed as <b>${esc(S.me?.name || '')}</b>.`, {yes: 'Delete', field: `type ${esc(name)} to confirm`});
    if (typed === false) return;
    if (typed !== name) return notice('the name typed is not this project — nothing was deleted', 'bad');
    await act(api(`/api/projects/${encodeURIComponent(name)}`, {method: 'DELETE'}), {ok: leave});
}

// Where the goal stands, in words a person reads without the canon: the brand's dot is the one real done,
// and every way of NOT being delivered is marked — the runs looked for are often the ones that did not make it.
export function where(p, busy) {
    const r = p.goal;
    // a project with no goal yet but work on it is the system authoring its plan — at work, never «no goal yet» as if idle
    // (the author, 2026-10-30: «инфу о том что 7 докеров идут вижу … а самой строки в проектах нет»)
    if (!r) return busy ? ['live', 'the plan being authored'] : ['empty', 'no goal yet'];
    // a closed goal in the header's word; the list's row says what a cancelled one lacks
    // …an open goal a FAIL left on the issuer's decision is ESCALATED, which settles nothing (§12.5): said as the header says
    // it, never «failed» — a re-ASSIGN continues the goal (audit 12-01, W15)
    const word = goalWord(r) || (r.state === 'ESCALATED' ? 'escalated, the issuer decides' : '');
    if (word) return [word === 'done' ? 'done' : 'bad', word === 'cancelled' ? 'cancelled · not delivered' : word];
    // a stop is the person's act on the run, not a failure: said as theirs, with why — and while sessions it let
    // finish still run, as stopping (the engine's three states, `run_state`)
    const stop = p.stopped;
    // …its why on hover: written by whoever stopped it, it ran to a paragraph where every other status is a phrase
    // …a count its own mark (audit A5)
    // …a server's start holds every project that stood, people's too: that is no one's stop, and whether anything waits for
    // Start is said on the project's own page — the row says where the project stands
    if (stop && !stop.hold) return ['open', busy ? 'stopping' : 'stopped', stop.why, busy && [busy, 'still at work'], `by ${stop.by}`];
    if (busy) return ['live', 'running', '', [busy, 'at work']];
    const since = p.t ? ` · last act ${when(p.t)}` : '';
    if (r.state === 'ESCALATED') return ['bad', `awaits a decision${since}`];
    // acted lately: a run another process drives (an AUTO dispatcher, an E3 container) is in no registry of
    // this server's, so its last act is all that can be said — whether it still lives, or a look woke it once
    if (recent(p)) return ['open', since.slice(3)];
    // NOT FINISHED, whatever its state says: most such roots are runs whose process is long gone, and
    // "in progress" said the opposite
    return ['bad', `unfinished${since}`];
}

const DAY = 86400e3;
const day = t => { const d = new Date(t * 1e3); d.setHours(0, 0, 0, 0); return d.getTime(); };
function dayName(ms) {
    const today = day(Date.now() / 1e3);
    return ms === today ? 'Today' : ms === today - DAY ? 'Yesterday'
        : dayLong(ms);
}
const recent = p => p.t && Date.now() / 1e3 - p.t < DAY / 1e3;
// the server's epoch seconds, said as fmt.js says a moment
const when = (t, ref) => clockAt(t * 1e3, ref && ref * 1e3);

// A row is timed by what its group is about, one rule a group: the last day's band by the last act, the launch beside
// it (an old run woken today reads as woken); a launch group by the launch, a finished or stopped run's last act beside
// it (how long it ran) — said only on another day before, which read as some rows having it and others not (the
// author). An unfinished one says its last act in its status. The model comes before the time: the line is cut at its end.
function row(p, busy, active) {
    const [cls, text, why, count, tail] = where(p, busy), r = p.goal, cur = p.n === S.project;
    const acted = active ? r?.started && `launched ${when(r.started)}`
        : (terminal(r?.state) || p.stopped) && r?.started && p.t && `until ${when(p.t, r.started)}`;
    const t = active ? p.t : r?.started;
    return `<a class="pl-row${cur ? ' cur' : ''}" href="?project=${encodeURIComponent(p.n)}">`
        + `<span class="pl-time">${t ? hm(t * 1e3) : ''}</span>`
        + `<span class="pl-what"><b${TIP.cell(r?.name || p.n)}>${esc(r?.name || p.n)}</b><i>${[p.n, (p.models || []).map(modelName).join(' + '), acted].filter(Boolean).map(x => `<span>${esc(x)}</span>`).join('')}</i></span>`
        + `<span class="pl-where ${cls}"${TIP.where(why)}>${esc(text)}${count ? tally(...count) : ''}${tail ? ` ${esc(tail)}` : ''}${cls === 'done' ? '<i class="brand-dot"></i>' : ''}</span>`
        + `<span class="pl-mode">${esc(p.mode || '')}</span><span class="pl-res">${ofProject(p.n)}</span>`
        + `<span class="pl-cost">${p.cost ? usd(p.cost) : ''}</span></a>`;
}

function draw() {
    const q = $('pl-search').value.trim().toLowerCase(), busy = busyByProject();
    // …by what its row says: its status and its day too («cancel» found none of seven cancelled rows — audit A15)
    const hits = (all || []).filter(p => !q || [p.n, p.goal?.name || '', ...(p.models || []).map(modelName),
            where(p, busy[p.n]).filter(x => typeof x === 'string').join(' '), p.goal?.started ? dayName(day(p.goal.started)) : '']
        .some(x => x.toLowerCase().includes(q)));
    // TWO QUESTIONS, TWO AXES: what is acting now — the last day's acts, newest first, the server's own order —
    // and what each run was, by when it was launched (author, 2026-10-24: «мои текущие или последние прогоны …
    // хотя бы от какой даты»). By the last act alone, old runs a read woke buried the day's launches; by the
    // launch alone, the runs acting today sank under September. A project with no goal is no run: it goes last.
    const active = hits.filter(p => (p.goal && recent(p)) || (!p.goal && busy[p.n]));
    const runs = hits.filter(p => p.goal && !recent(p)).sort((a, b) => b.goal.started - a.goal.started);
    let last = null, html = '';
    [...active, ...runs, ...hits.filter(p => !p.goal && !busy[p.n])].slice(0, shown).forEach(p => {
        const on = active.includes(p), d = on ? 'active' : p.goal ? day(p.goal.started) : 0;
        if (d !== last) html += `<div class="pl-day">${on ? 'acted in the last 24 hours'
            : d ? 'launched ' + dayName(d).toLowerCase() : 'no goal'}</div>`;
        last = d;
        html += row(p, busy[p.n], on);
    });
    // one head over the columns: the mode's column said nowhere else (audit AQ4)
    const head = '<div class="pl-row pl-head"><span></span><span>run</span><span>where it stands</span><span>mode</span><span>resources</span><span>cost</span></div>';
    morph($('pl-list'), machine() + hostLine() + (html ? head + html : '<div class="pn-meta">no project matches</div>'));
    $('pl-count').innerHTML = tally(`${hits.length}/${(all || []).length}`, 'shown');
    $('pl-more').hidden = hits.length <= shown;
    $('pl-more').textContent = `show ${Math.min(SHOWN, hits.length - shown)} more`;
}

// the picker's button opens it and, pressed again, closes it — as any drop-down does
export async function toggleProjects() {
    if (!panel().hidden) return closeProjects();
    panel().hidden = false;
    shown = SHOWN;
    await refreshProjects();
    draw();
    readResources();
    $('pl-search').focus();
}
export const closeProjects = () => { panel().hidden = !!PROJECT; };

// AN ADDRESS THAT NAMES NO PROJECT SHOWS NONE: it read the server's active project, whichever an agent had last used, so
// a bare link opened someone's run and woke its engine (the author, 2026-11-03: «прямая ссылка должна давать пустой проект
// наверное либо его отсутствие»). The page is the list, read from the files, on the server's own feed, which builds no engine.
// a new project is a move like any other: not offered to a browser that signs as no one (critic 2), who is told instead how
// to sign in (critic 3: the list said nothing)
export const offerNew = () => { $('project-new').hidden = !signsAs().length;
    $('project-signin').hidden = !!signsAs().length; $('project-signin').innerHTML = coded(lift()); };

export async function listOnly() {
    document.body.classList.add('no-project');
    const again = async () => { S.inflight = (await getJSON('/api/runtime').catch(() => null))?.in_flight || []; await refreshProjects(); draw(); readResources(); };
    // a process that ended may have closed a run: its row is read again, once a burst of them has settled
    let soon;
    const moved = d => { S.inflight = d.in_flight || []; draw(); clearTimeout(soon); soon = setTimeout(refreshProjects, 500); };
    panel().hidden = false;
    await again();
    connectWS({inflight: moved, resources: onReading, projects: refreshProjects, opened: again, resync: again});
}
export const moreProjects = () => { shown += SHOWN; draw(); };

// AGENTS ON THIS MACHINE, OUTSIDE DOCKER: the installation's one switch of isolation, the person's act on the page alone —
// an environment variable or a file the code client can write is no record of the person's (instruction audit row 7). Off
// by default; on, it says on every look that the work it lets run is not isolated. A reader sees where it stands, no switch.
// ITS STATE IS THE SERVER'S WORD, READ IN ONE PLACE: the answer to the move, else the runtime — read when the list draws,
// when the tab is looked at again, and before a move is asked; a read begun before the last move is dropped (it could only
// say the old state); a server that did not answer, or answered not-ok, is «not known», never the last state seen (two
// critics: the page said Off over a server turned on — stale, raced, or a 500 taken for «no switch»)
let hostRuns = null, hostSeq = 0;     // null: this server has no such switch; 'unknown': it did not say
const readHostRuns = async () => {
    const n = ++hostSeq;
    const r = await api('/api/runtime', bounded()).then(async x => x.ok ? x.json() : 'unknown').catch(() => 'unknown');
    if (n !== hostSeq) return hostRuns;
    hostRuns = r === 'unknown' ? r : typeof r?.local_agents === 'boolean' ? r.local_agents : r && !('local_agents' in r) ? null : 'unknown';
    return hostRuns;
};
addEventListener('visibilitychange', async () => { if (!document.hidden && !panel().hidden) { await readHostRuns(); draw(); } });
// what the switch governs, as SECURITY.md states it: the work the system dispatches; a person's own agent works here either way
const HOST_NOTE = {
    true: 'ON — work the system dispatches (an executor\'s, a scope\'s, a parent\'s consent) with no container declared runs here as you: your files, your network, your accounts. It is not isolated.',
    false: 'Off — work the system dispatches runs only in a container; with none declared it is refused, not run here. On this machine either way: work your own agent does in its chat, its checks, the system’s answer to a dispute that work raises, and, for a project with no execution declared, the reader of the plan’s documents.',
    unknown: 'Not known — the server did not say where dispatched work may run now.'};
const hostLine = () => { if (hostRuns == null) return '';
    const can = signsAs().length && hostRuns !== 'unknown', on = hostRuns === true;
    return `<div class="rs-host${on ? ' on' : ''}${hostRuns === 'unknown' ? ' unknown' : ''}">`
        + (can ? `<button class="rs-switch" role="switch" aria-checked="${on}" aria-describedby="rs-host-note" data-action="local-agents">` : '<span class="rs-switch">')
        + `<span class="rs-knob"></span>Run agents on this machine, outside Docker${can ? '</button>' : '</span>'}`
        + `<div class="pn-meta rs-note" id="rs-host-note">${HOST_NOTE[hostRuns]}`
        + (hostRuns === 'unknown' ? ' <button class="rs-reread" data-action="local-agents-read">read it again</button>' : '') + '</div></div>'; };
export const rereadHostRuns = async () => { await readHostRuns(); draw(); };
export async function switchHostRuns() {
    const shown_ = hostRuns;
    // …it moved elsewhere since it was drawn: shown and said, never switched blind nor changed under the finger in silence
    if (await readHostRuns() !== shown_) { draw(); return typeof hostRuns === 'boolean' && notice(`It was changed elsewhere: now ${hostRuns ? 'ON' : 'Off'}.`); }
    if (typeof hostRuns !== 'boolean') return draw();
    const allow = !hostRuns;
    const yes = await askInPage((allow
        ? 'Let agents run on this machine, outside Docker? Work the system dispatches with no container declared then runs here as you — '
          + 'with your files, your network and your accounts — and nothing it does is isolated.'
        : 'Stop agents running on this machine? Work the system dispatches then runs only in a container, and is refused without one.')
        + ` Signed as <b>${esc(S.me?.name || '')}</b>.`, {yes: allow ? 'Allow' : 'Turn off'});
    if (!yes) return;
    const n = ++hostSeq;                  // …every read begun before the move is now stale
    let said;
    const no = await act(post('/api/local_agents', {allow}, bounded()).then(r => (said = r.clone(), r)),
        {what: allow ? 'Agents on this machine' : 'Agents back in Docker', ok: null});
    const answer = no ? undefined : (await said?.json().catch(() => null))?.local_agents;
    if (typeof answer === 'boolean' && n === hostSeq) hostRuns = answer; else await readHostRuns();
    if (!no && hostRuns !== allow)        // …asked one way, answered the other: said, not left to be noticed
        notice(`The server ${typeof hostRuns !== 'boolean' ? 'did not say where dispatched work may run now' : `kept agents ${hostRuns ? 'on this machine' : 'in Docker'}`}.`, 'bad');
    draw();
}
export const searchProjects = () => { shown = SHOWN; draw(); };
