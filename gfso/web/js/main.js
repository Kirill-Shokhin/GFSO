// Wiring: the page's start, its refresh policy, and the one dispatch from `data-action` controls and
// live messages to the units that own them. No unit imports another's handlers; they meet here.
import {$, esc, coded, ages, phone} from './dom.js';
import {PROJECT, TASK, GOAL, FOCUS, TOP, getJSON, post, singleFlight, whenMoved, movedBy, pushStep, nameChosen} from './api.js';
import {S, kept, keep, takeRoster, signsAs, hereIn, mineShown, procs, inView, inside, goTo, goUp as up} from './state.js';
import {focus, watch, point, rebring} from './store.js';
import {loadCheckMap, terminal, FM} from './vocab.js';
import {loadGraph, hear, loadFrontier, loadReports, loadMetrics, loadRun, glanceRun, askGlance, askHeaderEarly, loadUsageSum, rebuildRun, runIsOpen, planned} from './model.js';
import {isHidden} from './fold.js';
import {initGraph, drawGraph, restyle, applyMineDim, toggleMine, annotate} from './graph.js';
import {drawHeader, drawQuality, toggleReports, resolveReport, stopRun, startRun, setMode} from './header.js';
import {refreshProjects, offerNew, busyByProject, toggleProjects, closeProjects, moreProjects, searchProjects, deleteProject, listOnly, switchHostRuns, rereadHostRuns} from './projects.js';
import {selectTask, redrawPanel, panelOpened, closeSidebar, resign, openReader, closeReader, appointed} from './panel.js';
import {sendAction, submitActionForm, closeForm, recordVerdict, submitVerdict, aiDecompose, aiReview} from './acts.js';
import * as author from './author.js';
import * as goal from './goal.js';
import {mountDeck, paint as paintDeck, onPipeline, onInflight, foldDeck, askEarly} from './deck.js';
import {connectWS} from './live.js';
import {askProjectName, clearNotice, act, askInPage} from './overlays.js';
import {mountHints, LEAVING, PANEL} from './hints.js';
import {untip, TOUCH} from './tip.js';
import {drawPlanning, togglePlan, leavePlan} from './planning.js';
import {onReading, rereadResources} from './resources.js';
import {said} from './run.js';

// THE REFRESHES, each a read of the page's model (model.js) and then the drawing of what it read. SERIALISED (api.js
// singleFlight): a WebSocket transition and an ordinary refresh interleaving cleared the canvas under each other.
let graphRead = () => {};
// WHO THIS PAGE IS — its credential's names (`/api/whoami`), read once: signing in opens the page anew (`gfso ui`). «Mine»
// is a view over them: the toggle where there is a name, the choice of one where there are several, remembered per
// project — a person holds different names in different graphs; it signs nothing.
// A SERVER THAT IS NOT THIS ACCOUNT'S answers every read with a refusal (its door asks the OS whose process is on the other
// end of the socket): the page is that one state, in the door's own sentence — no sign-in, which cannot help here
const refusedPage = line => { if (document.querySelector('.refused-state')) return;   // …once: a tab come back to asks again (critic)
    document.body.classList.add('refused');
    document.body.prepend(Object.assign(document.createElement('div'), {className: 'refused-state', innerHTML: coded(hereIn(line || 'This gfso refuses this browser.'))})); };
async function whoAmI() {
    try { S.me = await getJSON('/api/whoami'); } catch (e) { S.me = null; }   // not heard: signed as no one, moves hidden
    if (S.me?.refused) return refusedPage(S.me.error);
    const names = signsAs(), pick = $('mine-name');
    const chosen = kept(`gfso.mine:${S.project}`) || '';
    S.mineName = chosen === '*' || names.includes(chosen) ? chosen : '';
    pick.innerHTML = `<option value="*">all my names</option>` + names.map(n => `<option value="${esc(n)}">${esc(n)}</option>`).join('');
    pick.value = mineShown();
    $('queue-toggle').hidden = !names.length;
    S.mineOnly = !!names.length && kept(`gfso.mineOnly:${S.project}`) === '1';
    $('queue-toggle').classList.toggle('active', S.mineOnly);
    offerNew();
    pick.closest('.mine-as').hidden = names.length < 2;
}
// when the last read of the graph began: news that came before it is in it
let graphReadAt = 0;
const refreshGraph = singleFlight(async () => {
    try { graphReadAt = Date.now(); const ok = await loadGraph(); $('mine-name').value = mineShown(); graphRead(); rebuildRun(); await drawGraph(ok); } catch (e) { console.error('refreshGraph:', e); } });
// A MOVE DOWN OR UP is drawn from what the page holds, no read: the new part's graph framed anew, its figures, its header;
// a chosen node outside the new part lets its panel go
const moveTo = singleFlight(async () => {
    // …nor the node gone into: its panel stood over the part it opened, its link dead (critic)
    if (focus().select && (!inView(focus().select) || focus().select === TOP)) point('select', null);
    S.usageSum = null;   // …the part come to has its own sum, none said before it comes (critic: the left view's stood 2 s)
    untip(); rebuildRun(); $('mine-name').value = mineShown(); await drawGraph(true, true);   // «Mine» follows the view's top
    if (focus().select && isHidden(focus().select)) point('select', null);   // …nor one folded away in the part come to (critic)
    paintDeck(); drawHeader();
    // …and the panel kept is read again in the view come to: its «Show it on the graph» stood after its own press (critic)
    loadUsageSum().then(paintDeck);
    if (focus().select) await selectTask(focus().select);
    nameChosen(focus().select); });   // …an entry stepped back to keeps the node it was made with (critic)
whenMoved(moveTo, inside);
addEventListener('popstate', () => nameChosen(focus().select));
// …the frontier and the reports asked together: one after the other they stood on the first paint's path (critic)
const refreshHeader = singleFlight(async () => { await Promise.all([loadFrontier(), loadReports(), planned()]); await drawHeader(); });
// …the metrics hold up nothing (5–8 s on a large graph, measured): the header's one line that reads them is drawn again when they come
const refreshQuality = singleFlight(async () => { await loadMetrics(); drawQuality(); if (S.frontier) drawHeader(); });
const runRead = singleFlight(loadRun);
const refreshDeck = singleFlight(async () => { await Promise.all([runRead(), loadUsageSum()]); paintDeck(); });
const refreshAll = async () => { await refreshGraph(); goal.labelGoalButton(); refreshQuality(); await refreshHeader(); };
// A LOAD READS WHILE IT DRAWS: the rest needs the graph's read, not its drawing, which held every read behind it for over a
// second on a phone. Nothing is painted over a drawing still under way: a chip pressed there would lose its unfolding.
// THE HEADER'S HEIGHT, RESERVED BEFORE THE FIRST FRAME: on a phone it wraps to three rows once the project's reads fill it,
// and filled after the graph was framed it pushed the canvas 45 px down under a finger aimed at a node (probe). The height
// it last took for this project is held until it is filled, then let go: a header shorter than kept gives the canvas room,
// which moves no node out of sight
// …kept per project AND width: the height a portrait phone kept, reserved on its landscape, framed the graph under a header
// twice its own and dropped it 3 s later (critic)
const HEADER_KEY = `gfso.header.${PROJECT}.${innerWidth}`, headerBar = () => document.querySelector('.header');
const headerReserved = () => { const h = kept(HEADER_KEY, Number); if (h) headerBar().style.minHeight = `${h}px`; };
const headerFilled = () => { const b = headerBar(); b.style.minHeight = ''; keep(HEADER_KEY, String(b.offsetHeight)); };
async function firstLoad() {
    // …what needs no graph is asked before it: the log's digest, the server's sum, the plan's quality — asked after the
    // graph was drawn, they waited ~350 ms of drawing (critic, 12-09)
    // …the graph's own reads asked first of all: the browser keeps six requests to a server at once, and queued behind the
    // header's they reached it ~100 ms late, then were laid out after the header's had answered (engineering, 12-09)
    const read = new Promise(go => { graphRead = go; }), drawn = refreshGraph();
    askGlance(); askHeaderEarly(); const sum = loadUsageSum(), metrics = loadMetrics();
    askEarly();   // …a deck left on a view of the calls asks them beside the log, not after the header (critic)
    await Promise.race([read, drawn]);
    goal.labelGoalButton();
    // …the run is built on the frontier (what waits on what), so it is painted once both have answered
    // …a read that never answers holds none of it past its bound: a header with what it has, its name and state, the chips
    // from the graph; what comes late is painted when it comes
    let painted = false, heard = false;
    const repaint = () => { rebuildRun(); paintDeck(); }, late = () => { if (painted) repaint(); };
    // …the reserved height let go once the header itself is filled, not after the quality read too (3.8 s on this server)
    const header = refreshHeader().then(() => { heard = true; headerFilled(); late(); });
    // …THE FIRST FRAME FROM THE SMALL READS: the graph's marks and In work from the log's digest (`S.glance`), the money
    // from the server's sum; the whole log, the narration and the verdicts (~12 MB on the development graph) are read
    // after it is painted — read beside it, they held the server's one process and the paint past a second (engineering,
    // 12-08: 1.66 s cold; the author: «ранее загрузка была сотни мс … для всей страницы»)
    const glance = Promise.all([glanceRun().then(annotate), sum]);
    // …the metrics hold up nothing: their line is drawn when they come, the header's again over them once it stands
    metrics.then(() => { drawQuality(); if (S.frontier) drawHeader(); });
    const asked = within(header).then(() => heard || drawHeader());
    // …built again over the frontier the header brought: the engine's waits, not the page's own edges
    const deck = Promise.all([within(glance), asked, drawn]).then(() => { repaint(); painted = true; });
    // …and what reads the whole run drawn again over it when it comes: the deck, the marks, the header, the open panel
    deck.then(() => runRead()).then(() => { repaint(); afterDeck(); });
    await Promise.all([drawn, asked]);
    // `?task=` opens its node on its tree: chosen, then gone to as a second press goes — into the part it is drawn in where
    // the view folds it away or gathers it into «N closed», else brought into sight where it stands
    if (TASK) { point('select', TASK); rebring(); }
    within(panelOpened()).then(() => deck).then(afterDeck);   // …the view framed on the canvas its panel leaves
}
// …the roster read again at each reload: a validator a mode registers after the page loaded is named as one (critic)
const readRoster = () => S.roster = Promise.all([getJSON('/api/runtime'), getJSON('/api/agents')])
    .then(([r, a]) => takeRoster(a.agents, r.system_model)).catch(() => { /* the rows say «the validator» bare */ });
S.reload = async () => { await Promise.all([refreshAll(), readRoster()]); if (focus().select) await selectTask(focus().select); };
// AFTER A MOVE THIS PAGE SENT: all of it, its node's panel first, is the transition's to read (settle, one read) — the whole
// reload beside it read the graph and the list twice per move, 1–3 s each on a large graph (measured). A move that moves no
// state, or a feed that is down, hears no transition: the whole is read after a moment then.
// …`sent` taken before the request: the transition is heard before the signal's own answer comes back (1.6 s against 5.2 s)
// a node this page's last move made or moved: its node, and the parts a split made
const ownOf = id => id === S.ownMove || (S.ownParts || []).includes(id);
const ownMovedSince = t => [S.ownMove, ...S.ownParts || []].some(x => movedAt.get(x) >= t);
S.afterMove = async (id, sent = Date.now()) => {
    await new Promise(go => setTimeout(go, 300));
    // …a move no transition is heard of is shown by its panel at once, as it was
    // …a transition of a part it made has read the open panel already (`settle`)
    if (id && id === focus().select && !ownMovedSince(sent)) await openFirst();
    await new Promise(go => setTimeout(go, 1500));
    if (ownMovedSince(sent)) return;
    // …its panel was read above: the rest is read, and the panel drawn again over it
    if (id && id === focus().select) { await Promise.all([refreshAll(), readRoster()]); if (!redrawPanel(id)) await openFirst(); } else await S.reload(); };
// …and the move ends with its reads: a node's news after it is anyone's (critic: kept until the next move, another party's
// change to a node once moved here was never shown)
const afterMove = S.afterMove;
S.afterMove = async (...a) => { try { await afterMove(...a); } finally { S.ownMove = null; S.ownParts = []; } };
const projects = () => refreshProjects().then(onInflight);
// NEWS ON THE NARRATION re-reads, once a burst of it has settled, as much as its widest line asked: the run always; the
// header; the open node's panel when a line names it (a dispute, a verdict, a validation change it with no transition);
// all of it — plan, header, panel, the goal form — for a mode or a plan changed. Each line read at once read the panel
// twice and the plan ten times over a burst of ten (critic 6)
let soon = null, paneled = 0, newsAt = 0, ownAt = 0;
const want = {header: false, panel: false, all: false};
const later = (o = {}) => {
    for (const k in o) want[k] ||= o[k];
    if (o.panel) newsAt = Date.now();
    if (o.own) ownAt = Date.now();
    clearTimeout(soon);
    soon = setTimeout(async () => {
        const w = {...want};
        for (const k in want) want[k] = false;
        // …«the plan changed» of this page's own move: its transition, where one was heard, has read the graph and the panel already
        // …only where a read of the graph began after its last line came: one begun before may miss what the line says (critic)
        if (w.own && !(graphReadAt >= ownAt)) w.all = true;
        if (w.all) { await S.reload(); goal.recheckHolds(); w.header = true; }   // …and the header again over the run read below
        if (w.quality) refreshQuality();
        if (!w.all && w.header) await refreshHeader();
        // …a read begun with the news (the line narrates the transition that was read) covers it; one begun before it does not (critic)
        // …and the panel by the graph's rule where the line was of a move made here: a read begun before it may miss it (critic)
        if (!w.all && focus().select && (w.panel && paneled < newsAt - 300 || w.own && !(paneled >= ownAt))) await openFirst();
        refreshDeck().then(drawPlanning);
    }, 1500);
};
// what reads the run once the deck has rebuilt it
// …the header drawn again over the run from the frontier it holds: read again, a load asked next_steps four to six times
// (engineering, 12-08: 295 KB, ~1 s each); one that failed is asked again
const afterDeck = () => { annotate(); S.frontier ? drawHeader() : refreshHeader(); drawPlanning(); if (focus().select) resign(focus().select); };
// the open node's panel read alone, now
const openFirst = (at = Date.now()) => selectTask(focus().select).then(() => { paneled = at; });
// …and the transitions heard, by node: a move the page sent itself waits for its own (`S.afterMove`)
const movedAt = new Map();
// A MOVE IS READ AT ONCE; moves arriving meanwhile share one more read: five at once read 21 times, a move every second never caught up (measured)
let settling = false, again = null;
// a read that hangs on a dead link holds no later move past this: the next read goes on without it
const within = read => Promise.race([read, new Promise(go => setTimeout(go, 5e3))]);
const settle = async o => {
    if (settling) { again = {graph: again?.graph || o.graph}; if (o.id && o.id === focus().select) openFirst(); return; }
    settling = true;
    try { for (let cur = o; cur; cur = again) { again = null;
        // …THE OPEN NODE'S OWN MOVE IS SHOWN FIRST, from its own reads (hundredths of a second): behind the whole graph,
        // the whole list and the frontier it showed at 12 s on a 933-node graph (measured, a copy of gfso-dev-draft) — the
        // author: «после нажатия сигнала как будто секунда задержки … ui не рефрешится пока не нажмешь»
        if (cur.id && cur.id === focus().select) await within(openFirst());
        if (cur.graph) await within(refreshGraph());
        refreshQuality(); await within(refreshHeader());
        // …AND THE OPEN PANEL IS RE-READ ON ANY TRANSITION: its checks are computed from the CHILDREN.
        // …once: the open node's own move was read above, and is drawn again here over the graph and the frontier just read
        if (focus().select && !(cur.id === focus().select && redrawPanel(focus().select))) await within(openFirst());
        // …the run read, the header drawn over it from the frontier just read, whenever it lands: the bound holds only the queue
        await within(refreshDeck().then(() => {
            annotate(); S.frontier ? drawHeader() : refreshHeader(); drawPlanning();   // a frontier read that failed is asked again
            if (focus().select) resign(focus().select);
        }));
    } } finally { settling = false; }
};

// THE COUNT OF WORK IN FLIGHT IS THE SERVER'S registry, not inferred from token ticks (an executor running
// tools sends none; author, 2026-09-24). A run starting or ending elsewhere changes the picker's line.
// The server's processes, as the server pushes them on every start and end (and as read once on load or reconnect).
async function applyInFlight(list) {
    const before = JSON.stringify(busyByProject()), here = () => JSON.stringify(procs().map(w => [w.verb, w.task_id]));
    const was = here();
    S.inflight = list || [];
    if (JSON.stringify(busyByProject()) !== before) projects();
    rebuildRun(); onInflight(); annotate();      // what runs now, read again from the run's last read
    drawPlanning();                              // …and the stage an authoring has reached comes on this same push
    // a process starting or ending here re-reads the graph and the header: a plan authored, or a session ending,
    // moves no transition this page hears, and the header said "no goal yet" through a whole planning (live run)
    if (here() !== was) { await S.reload(); refreshDeck().then(afterDeck); }
    if (S.runState?.state === 'stopping') refreshHeader();   // until the last session the stop let finish has ended
}
// who works what is the log's (a node taken), never a party's connection (the author, 11-18: «никаких консольных
// коннектов и костылей … инвариантно от исполнителя»; JOINT in-work rework, 11-18)
// …and the server's model, the one its validator runs on by default (the panel's Checker row)
const readInFlight = () => getJSON('/api/runtime').then(r => applyInFlight(r.in_flight))
    .catch(() => { /* the strip keeps its last count; the socket banner says when the server is gone */ });

const ACT = {
    'run-stop': async () => { if (await stopRun() === '') await refreshHeader(); },
    'run-start': async () => { if (await startRun() === '') await refreshHeader(); },
    // …the popover it was pressed in closes first: the question stood under it, its «Change» out of reach (probe)
    // …focus on the popover's own button before it asks: the pressed mode button is hidden with the popover, and the answer's
    // focus went to the page's body (critic)
    'set-mode': async (d, b) => { const pop = b.closest('.hd-quality');
        pop?.classList.remove('open'); pop?.querySelector('[aria-expanded]')?.setAttribute('aria-expanded', 'false');
        pop?.querySelector('[data-action="pop"]')?.focus();
        if (await setMode(d) === '') { await S.reload(); await refreshHeader(); } },
    'plan-toggle': () => togglePlan(),
    'resolve-report': d => resolveReport(d.id),
    // …who checks a part, its issuer's choice: redrawn from the server's answer either way — the browser ticks the box first,
    // and a refusal left it ticked over an engine holding it off (critic)
    // …from the panel's list: one the engine names, or anyone by name; a name not given leaves the standing one
    // …a name asked in the page, never a native prompt(), which blocks it (acts.js, wave 26)
    'set-checker': async (d, b) => { const named = b.value ? '' : await askInPage(esc(PANEL.askName), {yes: 'Appoint', field: 'their name'});
        const checker = appointed(b.value, d.was, () => named);
        if (checker) await act(post('/api/run/set_checker', {task_id: d.id, checker}), {what: 'Who checks this part', ok: null});
        await S.reload(); point('select', d.id); },
    close: () => point('select', null), select: d => (leavePlan(), point('select', d.id)), view: d => goTo(d.id), read: (d, b) => openReader(d.facet, b.classList.contains('fchip'), d.to),
    signal: sendAction, 'send-signal': submitActionForm, 'form-cancel': closeForm,
    verdict: recordVerdict, 'send-verdict': submitVerdict, 'ai-decompose': aiDecompose, 'ai-review': aiReview,
    edit: author.openEdit, decompose: author.openDecompose,
    mine: toggleMine, pop: (d, b) => b.setAttribute('aria-expanded', b.closest('.hd-quality').classList.toggle('open')), reports: toggleReports, 'close-modal': author.closeModal,
    projects: toggleProjects, 'projects-close': closeProjects, 'projects-more': moreProjects, 'local-agents': switchHostRuns, 'local-agents-read': rereadHostRuns, 'project-delete': deleteProject,
    'project-new': () => (closeProjects(), askProjectName({goal: true})),
    goal: goal.openGoal, 'goal-close': goal.closeGoal, 'gp-crit': () => goal.addCrit(), 'gp-suggest': goal.suggestCrits,
    'gp-scope': goal.addScope, 'gp-risk': goal.addRisk, 'gp-create': goal.createGoal, 'gp-plan': goal.planGoal,
    'edit-add-criterion': () => author.addEditCriterion(), 'edit-add-risk': d => author.addEditAcceptedRisk(d.register),
    'submit-edit': author.submitEdit, 'add-child': author.addChildForm, 'submit-decompose': author.submitDecompose,
    'child-suggest': author.suggestChildCriteria, 'child-criterion': author.addChildCriterion, 'child-risk': author.addChildAcceptedRisk,
};
// Esc closes whatever is open over the page: a popover, the reader, the goal form, the projects list
document.addEventListener('keydown', e => { if (e.key !== 'Escape' || WATCHES) return;
    // …one at a time, the node's panel last: its × says Esc
    const over = document.querySelector('.hd-quality.open') || $('reader')?.hidden === false || $('goal-panel')?.hidden === false;
    document.querySelectorAll('.hd-quality.open').forEach(p => { p.classList.remove('open'); p.querySelector('[aria-expanded]')?.setAttribute('aria-expanded', false); });
    closeReader(); goal.closeGoal(); closeProjects();
    if (!over && focus().select) point('select', null);
    else if (!over && FOCUS) up(); });                // …and with nothing open, up a level
// Backspace goes up a level too, as a file browser's does — never while a field is typed in
document.addEventListener('keydown', e => { if (e.key === 'Backspace' && FOCUS && !e.target.closest?.('input, textarea, select, [contenteditable]')) { e.preventDefault(); up(); } });
document.addEventListener('click', e => {
    const b = e.target.closest('[data-action]'), mine = e.target.closest('.hd-quality');
    // one popover at a time: a click anywhere else, or on a link inside one, closes the open ones
    document.querySelectorAll('.hd-quality.open').forEach(p => { if (p !== mine || (b && b.dataset.action === 'select')) { p.classList.remove('open'); p.querySelector('[aria-expanded]')?.setAttribute('aria-expanded', false); } });
    if (b) ACT[b.dataset.action](b.dataset, b);
    // a header popover opens below the toolbar, not over it: over it, it covered the toolbar's own "?" (critic 9).
    // Set on the header, not on the popover: the quality chip is rebuilt on every transition and took an inline top with it.
    const open = document.querySelector('.header .hd-quality.open');
    if (open) document.querySelector('.header').style.setProperty('--below-header', `${document.querySelector('.header').getBoundingClientRect().bottom + 8}px`);
    if (open) document.querySelector('.header').style.setProperty('--below-toolbar',
        `${(document.querySelector('.toolbar') || document.querySelector('.header')).getBoundingClientRect().bottom - open.getBoundingClientRect().top + 8}px`);
});
$('goal-panel').addEventListener('input', goal.recheck);
$('goal-panel').addEventListener('click', goal.recheck);   // a row removed by its ×
$('pl-search').addEventListener('input', searchProjects);
// a list's choice is its move: `data-change` names it as `data-action` names a press's
document.addEventListener('change', e => { const b = e.target.closest('[data-change]'); if (b) ACT[b.dataset.change](b.dataset, b); });
// …AND THE BAR IS ASKED AGAIN: the frontier's `mine` is computed FOR the identity in the box.
$('mine-name').addEventListener('change', e => { S.mineName = e.target.value; keep(`gfso.mine:${S.project}`, S.mineName);
    if (S.mineOnly) applyMineDim(); refreshHeader(); });
// …and read again when the tab is come back to: a sign-in made in another tab (`gfso ui`) left this one saying «sign in»
// until a reload by hand (critic) — what it offers follows the answer, its header and its open panel
document.addEventListener('visibilitychange', async () => {
    if (document.hidden) return;
    const was = JSON.stringify(signsAs());
    await whoAmI();
    if (JSON.stringify(signsAs()) === was || !PROJECT) return;   // …the list needs no more than whoAmI's own (critic 3)
    goal.labelGoalButton(); refreshProjects(); refreshHeader(); if (focus().select) selectTask(focus().select);
});
// …and the address names it from the first moment: watched only after the load's reads, a node chosen meanwhile was never named (critic)
watch((st, key) => { if (key === 'select') { nameChosen(st.select); st.select ? selectTask(st.select) : closeSidebar(); } });
// ON A PHONE THE BROWSER'S BACK IS THE WAY OUT A HAND REACHES FOR: it closes what is open, topmost first — a tip, a popover, the reader,
// a panel, the deck — and with nothing open says once that the next one leaves (the author, 2026-10-31: «интуитивно жмешь кнопку назад
// а не крестик»; 11-04: «любое движение привычное и вкладка у тебя слетела в пустую страницу»).
const STEPS = 12;
let warned = 0;
const closeTop = () => {
    if ($('ask-no')) return $('ask-no').click(), true;
    const modal = document.querySelector('.modal-bg.active');
    if (modal) return modal.classList.remove('active'), true;
    if ($('new-project-box')) return $('new-project-box').remove(), true;
    if ($('page-notice')) return clearNotice(), true;
    if ($('inline-form')?.innerHTML) return $('inline-form').innerHTML = '', true;
    const tipBox = $('tooltip');
    if (tipBox?.classList.contains('visible')) return untip(), true;
    const pop = document.querySelector('.hd-quality.open');
    if (pop) return pop.classList.remove('open'), pop.querySelector('[aria-expanded]')?.setAttribute('aria-expanded', 'false'), true;
    if ($('reader') && !$('reader').hidden) return closeReader(), true;
    if ($('goal-panel') && !$('goal-panel').hidden) return goal.closeGoal(), true;
    if (PROJECT && $('project-panel') && !$('project-panel').hidden) return closeProjects(), true;
    if (focus().select) return point('select', null), true;
    if (FOCUS) return up(), true;
    return !!PROJECT && foldDeck();
};
// A hand, not a width: a phone held sideways has one too. Back is not a history trick: Chrome's Back skips any entry a page laid without a gesture,
// so steps re-laid as Back was handled let the second Back leave (the author, 11-04: «как и с любыми двумя панелями подряд»). The browser's own
// answer is a close request: Back asks the open watcher, no history touched. Where it is missing, steps laid only under gestures, one per tap.
const hand = () => phone() || TOUCH.matches;
const say = () => { warned = Date.now();
    const note = document.body.appendChild(Object.assign(document.createElement('div'), {className: 'back-note', textContent: LEAVING}));
    setTimeout(() => note.remove(), 3000); };
const WATCHES = hand() && 'CloseWatcher' in window;
if (WATCHES) {
    let w = null;
    const arm = () => { w = new CloseWatcher(); w.onclose = () => { w = null;
        if (closeTop()) return arm();
        if (Date.now() - warned < 3000) return history.back();
        say(); arm(); }; };
    arm();
    addEventListener('pointerup', () => { if (!w) arm(); }, true);
} else if (hand()) {
    addEventListener('pointerup', () => { const n = history.state?.gfsoSteps || 0; if (n < STEPS) pushStep({gfsoSteps: n + 1}); }, true);   // …each a place of its own in the tab's history (api.js)
    addEventListener('popstate', e => { if (movedBy(e) || closeTop()) return;
        if (Date.now() - warned < 3000) return history.go(-(history.state?.gfsoSteps || 0) - 1);
        say(); });
}

const NEWS = {
    // a stop or start made anywhere — the page, the CLI, MCP — is the engine's `pause` line: the header re-reads the run
    pause: () => (projects(), {header: true}),
    // a mode or its settings set anywhere: who holds what, what each node offers, the goal form's readiness
    mode: () => ({all: true}),
    tech_report: () => ({header: true}),
    // a console's witness saw a write past the system: its count is the metrics' (engineering's push, 11-19)
    witnessed: () => ({quality: true, header: true}),
    // …and a background reading of it that came out different (engineering, 12-05: the git reading refreshes behind the read)
    past_read: () => ({quality: true, header: true}),
    // a call booked: a project that "never ran" has run now, and its Delete goes
    usage: () => { if (!$('project-delete').hidden) projects(); },
    // the plan changed with no transition — a Dep edge, an assignee, a criterion, a node created, an agent registered
    graph: d => ownOf(said(d.msg).node) ? {own: true} : {all: true},
    // the accepted result reached the user's repository, a moment after the verdict that closed the goal
    landed: () => ({all: true}),
};
const LIVE = {
    // NEWS ON THE NARRATION re-reads what it changed — no reload is ever needed to see what the server holds (the author,
    // 2026-10-31: «если пользователю требуется руками нажать обновление страницы - это либо перезапущен сервер, либо баг»)
    pipeline: d => { if (onPipeline(d)) later({panel: said(d.msg).node === focus().select, ...NEWS[d.source]?.(d)}); },
    reject: d => later({panel: d.task_id === focus().select}),   // a refused move is in the run's log: its row comes in
    projects,                                          // a project appeared
    resources: onReading,                              // the server took a new reading of Docker
    // this tab's own project came to exist while the feed was refused: nothing of it was pushed here, so read it all
    async reopened() { await S.reload(); await readInFlight(); refreshDeck().then(afterDeck); },
    inflight: d => applyInFlight(d.in_flight),         // a process of the server started or ended
    opened: () => readInFlight(),
    // a plan was written or refined for this project: the canvas shows it until the go
    async plan_written() { await S.reload(); drawPlanning(); },
    // the feed was lost and is back: what happened meanwhile reached no one, so read it all once
    async resync() { await readInFlight(); await S.reload(); refreshDeck().then(afterDeck); rereadResources(); if (!FM.loaded) loadCheckMap(); },
    async transition(d) {
        const t = S.tasks.find(x => x.id === d.task_id);
        if (t) t.state = d.new_state;                  // the tooltip reads the cache
        // …and so do Events' word and the panel's wait, off the graph read: with no process moving they stayed stale (critic)
        const drawn = S.graph.nodes.find(x => x.id === d.task_id); if (drawn) drawn.state = d.new_state;
        hear(d.task_id, d.new_state);                  // …and a graph read already out does not undo it
        movedAt.set(d.task_id, Date.now());
        rebuildRun();                                  // …and what runs now is read again over the new state
        // A node that SETTLES changes more than its colour — how it closed is drawn on it — so terminal
        // transitions take the long way round, which is one read.
        // …and a move made here is read with its graph, once and after its panel: what it changes beside the state (who owes the
        // verdict, the round) stayed as before the move (critic)
        settle({id: d.task_id, graph: !restyle(d.task_id, d.new_state) || ownOf(d.task_id) || terminal(d.new_state) || d.new_state === 'ESCALATED'});
    },
};

async function init() {
    mountHints();
    if (!PROJECT) { await whoAmI(); return S.me?.refused || listOnly(); }   // the list too: who it is, read by the one owner
    // THE PAGE MUST FAIL LOUDLY, NOT BLANKLY: with the graph library missing a first-time user saw a toolbar over an
    // empty page and no error (2026-09-02). It is served from here now (js/vendor), so missing it means this installation
    // lacks the file or it changed and its pinned hash refused it.
    if (!window.cytoscape || !window.dagre) {
        $('cy').innerHTML = '<div class="cy-failed">'
            + '<b>The graph library did not load.</b><br><br>This page runs cytoscape and dagre from its own server '
            + '(<code>/js/vendor/</code>); this installation is missing them, or a file changed and its pinned hash '
            + 'refused it. Everything else works: the API is local (<code>/api/tasks</code>, <code>/api/graph</code>), '
            + 'and <code>gfso status</code> prints the same graph in a terminal with no browser at all.</div>';
        return refreshHeader();                        // …and the header still comes: it is a local read
    }
    // WHO THIS PAGE IS comes before anything it offers: every panel and the header draw its moves by it
    const checks = loadCheckMap();
    // the roster, for who is the system's validator and the model it runs on (state.js `takeRoster`): read before any panel
    readRoster();
    await whoAmI();
    if (S.me?.refused) return;
    await checks;
    mountDeck(); headerReserved();
    // A DISPLAY CLOCK, not a poll: while something runs, the ages it shows ("validating · 2m") and the open bars grow
    // with time and with nothing pushed — a session busy with tools streams no tokens. Minutes are the coarsest unit
    // shown, so 30 s keeps every figure within half its own step; no server read. A call booked in the ledger arrives
    // as the engine's `usage` line, which re-reads the run.
    setInterval(() => { if (runIsOpen()) { rebuildRun(); paintDeck(); } drawPlanning(); }, 30e3);
    // …and a figure in seconds is set each second, in place (dom.js `since`): nothing is redrawn, nothing read
    setInterval(ages, 1e3);
    await initGraph();
    await firstLoad();
    if (GOAL && !S.tasks.length && signsAs().length) goal.openGoal();     // a new project's first act: its goal
    // the picker's name is its own read, so a feed that cannot open does not leave it blank
    projects();
    connectWS(LIVE);
}

// …AFTER the deferred graph libraries have run, or every load reports them missing.
if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
else init();
