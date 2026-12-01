// Acts on an existing node: its FSM signals, a recorded verdict, and the two AI runs over its subtree.
// EVERY SIGNAL THAT CARRIES TEXT ASKS FOR IT IN THE PANEL: a native `prompt()` is one line, unstylable,
// and BLOCKS the page — a tester's tab froze on `Deliver` and the delivery was lost (wave 26).
import {$, esc, data} from './dom.js';
import {task, post} from './api.js';
import {S, taskOf, hasKids} from './state.js';
import {mark, PLAN_COST, criteriaOf} from './vocab.js';
import {notice, clearNotice, askInPage, act} from './overlays.js';
import {openEdit} from './author.js';

// the criteria a verdict is over — a Dep edge's bare declaration is none, and a FAIL may not name it
const critNames = id => criteriaOf(taskOf(id));

const form = html => {
    const f = $('inline-form');
    if (f) f.innerHTML = `<div class="section act-form">${html}</div>`;
};
export const closeForm = () => { const f = $('inline-form'); if (f) f.innerHTML = ''; };
const buttons = (attrs, label) => `<div class="actions act-buttons">`
    + `<button class="btn btn-sm"${data(attrs)}>${label}</button>`
    + `<button class="btn btn-sm btn-muted" data-action="form-cancel">Cancel</button></div>`;
const faint = (text, cls = '', tag = 'div') => `<${tag} class="act-faint${cls}">${text}</${tag}>`;

// A BLOCK NAMES WHAT IT WAITS ON, AND ITS ANSWER CONFIRMS OR REFUTES IT (§11.3, §15.5): each prerequisite node a BLOCK names
// is a provisional Dep edge, fed to q_Dep; RESOLVE_BLOCK confirms the ones that were real or refutes all (`external`).
// Sent bare from the page, a block named nothing and its answer adjudicated nothing (audit 12-01, W6).
export const nodesNamed = (text, tasks) => String(text || '').split(',').map(x => x.trim()).filter(Boolean)
    .map(x => (tasks.find(t => t.id === x) || tasks.find(t => (t.name || '').toLowerCase() === x.toLowerCase()) || {}).id || null);
export const blockBody = (reason, named) => named.some(x => x === null) ? null
    : {reason, ...named.length ? {blocker_task_ids: named} : {}};
// …none confirmed is «none was real» (`external`): an empty list reads at the door as «not given» and confirmed them all (critic, 12-01)
export const resolveBody = (action, waits, confirmed, none) => none || (waits.length && !confirmed.some(Boolean)) ? {action, external: true}
    : {action, ...waits.length ? {blocker_task_ids: waits.filter((w, i) => confirmed[i])} : {}};
function blockForm(a) {
    form(`<div class="section-title">${a.sig}</div>` + faint('Why the work cannot go on', ' block', 'label')
        + `<textarea id="sa-text" rows="3" class="act-field"></textarea>`
        + faint('What it waits on — the nodes, by id or name, comma-separated (each becomes a provisional dependency; empty if the cause is outside the graph)', ' block above', 'label')
        + `<input id="sa-nodes" class="act-field">` + buttons({...a, block: 1, action: 'send-signal'}, `Send ${a.sig}`));
}
let blockedOn = [];
async function resolveForm(a) {
    blockedOn = (await task(a.id).catch(() => null))?.blocked_by?.waits_on || [];
    form(`<div class="section-title">${a.sig}</div>` + faint('How the block was answered', ' block', 'label')
        + `<textarea id="sa-text" rows="3" class="act-field"></textarea>`
        + (blockedOn.length ? faint('Which of what it named were real prerequisites:', ' block above', 'label')
            + blockedOn.map((w, i) => `<label class="act-check"><input type="checkbox" id="sa-dep-${i}" checked> ${esc(taskOf(w)?.name || w)}</label>`).join('') : '')
        + `<label class="act-check"><input type="checkbox" id="sa-none"> none was a real prerequisite (the cause was outside the graph)</label>`
        + buttons({...a, resolve: 1, action: 'send-signal'}, `Send ${a.sig}`));
}

// `Fail` asked for failed criteria as free text, and a name outside the contract is refused (Inv-3) —
// so they are the node's own criteria, as checkboxes.
// A DELIVERY HANDS OVER THE ARTIFACT AND A SELF-CHECK (§11.2): at an internal node the verdict may read exactly that
// self-check (§11.3), and the page sent `result` alone (audit 12-01, W7). The build command rides it where the work needs one.
export const deliverBody = (result, self, build) => ({result, ...self ? {self_validation: self} : {}, ...build ? {build} : {}});
function deliverForm(a) {
    form(`<div class="section-title">${a.sig}</div>` + faint('result', ' block', 'label')
        + `<textarea id="sa-text" rows="4" class="act-field" placeholder="what you delivered, and what you checked about it"></textarea>`
        + faint('Your own check of it', ' block above', 'label')
        + `<select id="sa-self" class="act-field"><option value="">— none —</option><option>PASS</option><option>FAIL</option></select>`
        + faint('The command that builds it from the committed files (empty: none, or make where there is a Makefile)', ' block above', 'label')
        + `<input id="sa-build" class="act-field">` + buttons({...a, deliver: 1, action: 'send-signal'}, `Send ${a.sig}`));
}

export function sendAction(a) {
    if (a.sig === 'DELIVER') return deliverForm(a);
    if (a.sig === 'BLOCK') return blockForm(a);
    if (a.sig === 'RESOLVE_BLOCK') return resolveForm(a);
    // …the dispute's positive closure carries the corrected contract (§11.2 ACCEPT_CHALLENGE(new_spec), audit 12-01, W5)
    if (a.sig === 'ACCEPT_CHALLENGE') return openEdit({id: a.id, risks: a.risks, answer: 1});
    if (!a.prompt && !a.fail) return submitAction(a.id, a.sig, {});
    form(`<div class="section-title">${a.sig}</div>`
        + (a.prompt ? faint(a.prompt, ' block', 'label')
            + `<textarea id="sa-text" rows="4" class="act-field" placeholder="${
                a.prompt === 'result' ? 'what you delivered, and what you checked about it' : a.prompt}"></textarea>` : '')
        + (a.fail ? faint("Which criteria failed — a FAIL must name at least one, and only this node's own (Inv-3).", ' above')
            + critNames(a.id).map((c, i) => `<label class="act-check"><input type="checkbox" id="sa-fail-${i}"> ${esc(c)}</label>`).join('') : '')
        + buttons({...a, action: 'send-signal'}, `Send ${a.sig}`));
}

export function submitActionForm(a) {
    const body = {};
    if (a.deliver) {
        const result = $('sa-text')?.value || '';
        if (!result.trim()) return notice('result is required', 'bad');
        return submitAction(a.id, a.sig, deliverBody(result, $('sa-self')?.value || '', $('sa-build')?.value.trim() || ''));
    }
    if (a.block) {
        const reason = $('sa-text')?.value.trim() || '', b = blockBody(reason, nodesNamed($('sa-nodes')?.value, S.tasks));
        if (!reason) return notice('say why the work cannot go on', 'bad');
        if (!b) return notice('a node named is not in this graph — name each by its id or its exact name', 'bad');
        return submitAction(a.id, a.sig, b);
    }
    if (a.resolve) {
        const action = $('sa-text')?.value.trim() || '';
        if (!action) return notice('say how the block was answered', 'bad');
        return submitAction(a.id, a.sig, resolveBody(action, blockedOn, blockedOn.map((w, i) => !!$('sa-dep-' + i)?.checked),
                                                     !!$('sa-none')?.checked));
    }
    if (a.prompt) {
        const v = $('sa-text')?.value || '';
        if (!v.trim()) return notice(`${a.prompt} is required`, 'bad');
        body[a.prompt] = v;
    }
    if (a.fail) {
        body.failed_criteria = critNames(a.id).filter((c, i) => $('sa-fail-' + i)?.checked);
        if (!body.failed_criteria.length) return notice('a FAIL must name at least one failed criterion (Inv-3)', 'bad');
    }
    return submitAction(a.id, a.sig, body);
}

async function send(url, body, what) {
    clearNotice();
    await act(post(url, body), {what, ok: async () => { closeForm(); await S.reload(); }});
}
const submitAction = (id, signal, extra) => signal === 'REOPEN'
    ? send('/api/run/reopen', {task_id: id}, 'the engine refused the reopen')
    : send('/api/run/signal', {task_id: id, signal, ...extra}, 'the engine refused that signal');
// …each signed by the page's session, never by a name sent: the server signs as the holder of the role (signin.py)

// A verdict is per CRITERION: the engine refuses a PASS silent about one, and text that only restates
// the verdict ("ok") — neither of which a one-line prompt could avoid.
export function recordVerdict({id, as}) {
    const d = taskOf(id);
    // …each criterion's pinned checks, to tick the ones run: the engine credits a PASS only with the probes it names
    // (`ran`), and a typed line alone was refused on every seam (a probe, 2026-11-14)
    const pinned = c => { const cr = (taskOf(id).criteria || []).find(x => x.name === c) || {};
        // …and the DONE parts' pinned checks the criterion rests on: a whole's verdict accounts for them too (critic)
        return [...(cr.check || []).map((p, j) => ({id: cr.probe_ids?.[j], what: p.behaviour || p.command})),
                ...(cr.part_probes || []).map(p => ({id: p.id, what: `${p.check} (part's ${p.criterion})`}))].filter(p => p.id); };
    const rows = critNames(id).map((c, i) => `<div class="act-crit">${faint(esc(c), ' block', 'label')}`
        + pinned(c).map((p, j) => `<label class="act-small"><input type="checkbox" id="ran-${i}-${j}" data-probe="${esc(p.id)}"> I ran: ${esc(p.what)}</label>`).join('')
        + `<input id="obs-${i}" class="act-field" placeholder="what you ran and what it printed">`
        + `<label class="act-small"><input type="checkbox" id="fail-${i}"> this criterion FAILED</label></div>`).join('');
    form(`<div class="section-title">Record a verdict</div>`
        + faint('One line per criterion, naming what you ran and what it showed. "ok" is refused: it restates the verdict instead of recording a check.', ' below')
        // …signed as the node's issuer where that name is yours, else your own name (`user`) — the door's choice, said (panel.js)
        // …and where that name is the node's own executor, said as what the record will be: its self-check (§10.3), never
        // an independent verdict (critic 2: «never its executor (ui-draft)» beside «Signed as ui-draft»)
        + faint(as && as === d.assignee
            ? `Signed as <b>${esc(as)}</b>, this node's own executor: recorded as its self-check, not an independent verdict.`
            : `Signed as ${as ? `<b>${esc(as)}</b>` : "this node's issuer where that name is yours, else your own name"}`
              + ` — never its executor (${esc(d.assignee || '?')}).`, ' below')
        + (rows || '<div class="act-small">This node has no criteria, so there is nothing a verdict could be about.</div>')
        + buttons({action: 'send-verdict', id}, 'Record'));
}

export function submitVerdict({id}) {
    const crits = critNames(id), failed = crits.filter((c, i) => $('fail-' + i)?.checked);
    const ran = i => [...document.querySelectorAll(`[id^="ran-${i}-"]:checked`)].map(x => x.dataset.probe);
    const observed = Object.fromEntries(crits.map((c, i) => [c, ran(i).length ? {note: $('obs-' + i)?.value || '', ran: ran(i)} : $('obs-' + i)?.value || '']));
    // e.g. reviewer == executor — the engine refuses
    return send('/api/run/record_verdict', {task_id: id, observed, verdict: failed.length ? 'FAIL' : 'PASS',
                                            failed_criteria: failed}, 'the engine refused that verdict');
}

// An authoring past its call (`tools_llm._written_past_its_call`) goes on in the server, its whole answer kept by the
// handle its call named (`writing`): read again every two seconds until it is no longer `{writing}`, then its answer
const second = () => new Promise(ok => setTimeout(ok, 2000));
export const answered = async d => {
    while (d.writing) {
        await second();
        d = await (await post('/api/run/auto_decompose', {writing: d.writing})).json().catch(() => ({}));
    }
    return d;
};
// what refused it, or ''
export const refusedBy = d => d.refused || d.error ? String(d.error || d.refused) : '';

export async function aiDecompose({id}) {
    const kids = hasKids(id);
    // …and what it may do to the node's own contract is asked BEFORE, never only warned after (§12.10: the issuer does not
    // swap criteria under a node silently; audit 12-01, W16): where this node's holder is also its issuer, the authoring may
    // rewrite its criteria as well as split it
    const d = taskOf(id), self = d && d.assignee && d.parent_id && taskOf(d.parent_id)?.assignee === d.assignee;
    if (!(await askInPage(`${kids ? 'Refine the existing decomposition (one search↔audit round over the graph)'
            : 'Auto-decompose this node (search↔audit → verified subtree)'}? ${PLAN_COST}`
            + (self ? ' Its holder is also its issuer, so the authoring may also rewrite this node\'s own criteria (the old set stays in its history).' : '')))) return;
    // WHAT IT DID TO YOUR CONTRACT, SAID: authoring a subtree REWRITES the node's own criteria, and a tester's
    // four hand-written ones were replaced with no warning (wave 27). The old set is in the log (Inv-7).
    const before = critNames(id);
    const r = post('/api/run/auto_decompose', {request: taskOf(id).description || '', root_id: id, depth: 1});
    const refused = await act(r.then(x => x.clone()), {what: 'Decomposition refused', ok: null});
    await S.reload();
    // …and an authoring that added nothing says why: a model call refused for its credential answered 200 with holes,
    // and the page said nothing at all (a probe, 2026-11-14)
    if (!refused) try { let d = await (await r).json();
        if (d.writing) {
            notice('The authoring runs on in the server; the graph shows what it builds as it lands.');
            d = await answered(d);
            await S.reload();
            if (refusedBy(d)) notice(`Decomposition refused: ${refusedBy(d)}`, 'bad');
        }
        const holes = (d.holes || []).map(h => typeof h === 'string' ? h : h.why || h.reason || JSON.stringify(h));
        if (holes.length) notice(['The authoring left this open:', ...holes].join('\n'), 'bad'); } catch (e) { /* the act already said what it could */ }
    const after = critNames(id), gone = before.filter(n => !after.includes(n));
    if (gone.length)
        notice(`This rewrote ${id}'s own criteria: ${gone.join(', ')} ${gone.length > 1 ? 'are' : 'is'} no longer in the set `
               + `(the previous contract is in the node's history). Edit restores anything you meant to keep.`, 'bad');
}

export async function aiReview({id}) {
    if (!(await askInPage('Run the L2 checker over this decomposition (L0/L1 gate + one causal-entailment call)? It spends one model call.'))) return;
    // a refusal is said like any act's: read as a review, it fell through to «structurally clean»
    const r = post('/api/run/review_decomposition', {task_id: id});
    if (!(await act(r.then(x => x.clone()), {what: 'Review refused', ok: null}))) try {
        const d = await (await r).json();
        // …a check past a few seconds runs on in the server (`tools_llm._off_the_call`): its verdict lands on the panel
        if (d.running) notice('The L2 check runs on in the server; its verdict lands in the L2-review section of the panel.');
        else if (!d.gate_passed) notice('Gate FAILED — fix L0/L1 first:\n' + (d.l0l1_failures || []).join('\n'), 'bad');
        else if ((d.criteria_verdicts || []).length) {
            const lines = [...d.criteria_verdicts.map(v => `${mark(v.verdict)} ${v.criterion} — ${v.why}`),
                           ...(d.conflicts || []).map(c => `⚡ conflict [${(c.between || []).join(', ')}]: ${c.why}`)];
            // The register is NOT a discharge: an uncarried parent criterion (FM-1.d) is repaired on the PLAN or
            // refuted in writing; §9.2 holds risk EVENTS with an estimable P, and this forbids nothing (§1.3).
            notice((d.semantic_covered ? 'L2 checker: no gaps found (advisory — the real Level-2 verdict is execution; q_D watches it).\n\n'
                : 'L2 verdicts (advisory — repair the PLAN (edit criteria / map or add a child), or record why the finding is wrong (dispute_finding). NOT the risk register — §9.2 holds risk events, not uncovered entailment):\n\n')
                + lines.join('\n').slice(0, 1800));
        } else if (d.semantic_findings) notice('L2 (advisory):\n\n' + d.semantic_findings.slice(0, 1500));
        else notice('Structurally clean; checker not run (no LLM on this server).');
    } catch (e) { console.error('aiReview:', e); }
    await S.reload();     // the panel's stored L2-review section shows the fresh verdict
}
