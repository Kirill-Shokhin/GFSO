// Acts on an existing node: its FSM signals, a recorded verdict, and the two AI runs over its subtree.
// EVERY SIGNAL THAT CARRIES TEXT ASKS FOR IT IN THE PANEL: a native `prompt()` is one line, unstylable,
// and BLOCKS the page — a tester's tab froze on `Deliver` and the delivery was lost (wave 26).
import {$, esc, data} from './dom.js';
import {task, post} from './api.js';
import {S, taskOf, hasKids} from './state.js';
import {mark, PLAN_COST, criteriaOf} from './vocab.js';
import {notice, clearNotice, askInPage, act} from './overlays.js';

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

// `Fail` asked for failed criteria as free text, and a name outside the contract is refused (Inv-3) —
// so they are the node's own criteria, as checkboxes.
// ACCEPT_CHALLENGE is a ruling: it may retire the validator's findings standing on the node that the challenge named by
// id (`regression_probes`; tools.py `signal`), with the recorded why — sent bare it accepted the dispute and left every
// finding demanded (critic). The candidates are only the ids the standing CHALLENGE named; the door refuses others.
let ruling = [];
async function acceptChallenge(a) {
    const d = await task(a.id).catch(() => null);
    const said = [...(d?.audit || [])].reverse().find(x => x.signal === 'CHALLENGE' && !x.rejected)?.reason || '';
    // the engine keeps them as {criterion: [probes]} (engine/__init__.py); a finding is named by its id or its bare hash
    const rp = d?.regression_probes || [], all = Array.isArray(rp) ? rp : Object.values(rp).flat();
    ruling = all.filter(p => p?.id && (said.includes(p.id) || said.includes(String(p.id).split('#').pop())));
    if (!ruling.length) return submitAction(a.id, a.sig, {});
    form(`<div class="section-title">${a.sig}</div>`
        + faint('Findings the challenge names — tick those this ruling retires (they stop being demanded):', ' block', 'label')
        + ruling.map((p, i) => `<label class="act-check"><input type="checkbox" id="sa-ret-${i}"> ${esc(p.id)}`
            + `${p.criterion ? ` · ${esc(p.criterion)}` : ''}${p.command ? ` — <code>${esc(p.command)}</code>` : ''}</label>`).join('')
        + faint('Why (recorded with the ruling; needed when a finding is retired)', ' block above', 'label')
        + `<textarea id="sa-text" rows="3" class="act-field"></textarea>`
        + buttons({...a, retire: 1, action: 'send-signal'}, `Send ${a.sig}`));
}

// A PASS OVER A FINDING OUTSIDE THE CRITERIA: where the system confirmed one on this delivery and no one answered it, the
// engine holds a person's PASS until he says why he signs over it (its rule, 11-29: `needs: "justification"`); the page
// asks before he presses — the rows get_verdict says hold now — and again where the engine's refusal names them. While
// the system's run is still in course nothing is asked of him: he waits for it.
export const holdingRows = (rows, refused = false) => (rows || []).filter(o => refused || o.holds);
export const inCourse = rows => (rows || []).some(o => o.run_in_course);
export const overForm = (a, rows) => `<div class="section-title">${a.sig}</div>`
    + (inCourse(rows) ? faint(OVER.wait, ' block') + `<div class="actions act-buttons"><button class="btn btn-sm btn-muted" data-action="form-cancel">Close</button></div>`
        : faint(OVER.head, ' block', 'label')
        + `<ul class="item-list">${rows.map(o => `<li class="check-skip"><div class="verdict-body">${esc(o.what || '')}`
            + (o.evidence ? `<div class="verdict-evidence">${esc(o.evidence)}</div>` : '') + `</div></li>`).join('')}</ul>`
        + faint(OVER.why, ' block above', 'label') + `<textarea id="sa-text" rows="3" class="act-field"></textarea>`
        + buttons({...a, over: 1, action: 'send-signal'}, `Send ${a.sig}`));
const OVER = {head: 'The check of this delivery saw these outside the criteria, and no one has answered them:',
              why: 'Why you sign over them (recorded with your PASS)',
              wait: "The system's check of this delivery is still running — its findings decide whether PASS needs a reason. Wait for it."};
async function passOver(a) {
    const vr = await task(a.id, '/verdict').catch(() => null), rows = holdingRows(vr?.outside);
    return rows.length ? form(overForm(a, rows)) : submitAction(a.id, a.sig, {});
}

export function sendAction(a) {
    if (a.sig === 'ACCEPT_CHALLENGE') return acceptChallenge(a);
    if (a.sig === 'PASS') return passOver(a);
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
    if (a.over) {
        const why = $('sa-text')?.value.trim() || '';
        if (!why) return notice('say why you sign over what the check saw — it is recorded with your PASS', 'bad');
        return submitAction(a.id, a.sig, {justification: why});
    }
    if (a.retire) {
        const ids = ruling.filter((p, i) => $('sa-ret-' + i)?.checked).map(p => p.id), why = $('sa-text')?.value.trim() || '';
        if (ids.length && !why) return notice('say why these findings are retired — it is recorded with the ruling', 'bad');
        return submitAction(a.id, a.sig, ids.length ? {retire_findings: ids, justification: why} : {});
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
    : signal === 'PASS' ? sendPass(id, extra)
    : send('/api/run/signal', {task_id: id, signal, ...extra}, 'the engine refused that signal');
// …a PASS the engine holds for what the check saw comes back with the rows it holds on: asked for, not told as a refusal
export const heldFor = out => out?.accepted === false && out.needs === 'justification' ? holdingRows(out.outside, true) : null;
async function sendPass(id, extra) {
    clearNotice();
    const r = await post('/api/run/signal', {task_id: id, signal: 'PASS', ...extra}), rows = heldFor(await r.clone().json().catch(() => ({})));
    if (rows && !extra.justification) return form(overForm({id, sig: 'PASS'}, rows));
    await act(Promise.resolve(r), {what: 'the engine refused that signal', ok: async () => { closeForm(); await S.reload(); }});
}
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
    if (!(await askInPage(`${kids ? 'Refine the existing decomposition (one search↔audit round over the graph)'
            : 'Auto-decompose this node (search↔audit → verified subtree)'}? ${PLAN_COST}`))) return;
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
