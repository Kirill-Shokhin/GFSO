// Authoring contracts: a revision of a node (Edit) and a split into children (Decompose); their rows are forms.js.
import {$, el, esc} from './dom.js';
import {task, post} from './api.js';
import {S} from './state.js';
import {notice, act, askInPage} from './overlays.js';
import {frame} from './hints.js';
import {critRow, listRow, readCrits, readList, iso, suggest, asRead} from './forms.js';
import {terminal} from './vocab.js';

const modal = (id, on) => $(id).classList.toggle('active', on);
export const closeModal = ({modal: id}) => modal(id, false);

// ── Edit: a revision (RMW over edit_criteria / edit_accepted_risks / reassign) ──
const edit = {id: null, assignee: '', crits: [], risks: [], recorded: {}};
export const addEditCriterion = c => critRow($('edit-criteria-rows'), c, {cls: 'ec'});
export const addEditAcceptedRisk = value => listRow($('edit-accepted_risks-list'), 'excluded factor…', value);

// THE FORM AS IT OPENS ON THE NODE `d` (pure, so a test runs the page's own reading): WHOSE list it edits is whose word it
// writes (§9.2, §10.1) — the executor over its own split edits the split's register; anyone else, its issuer, the packet's
// pre-fill. The server routes the same way, and signs it as the name the panel was told (`moves.edit_accepted_risks`); a
// page that owns no such name has no list here.
export function editState(d, risksAs, answer) {
    const own = risksAs === (d.assignee || '') && (d.children || []).length > 0;
    const risks = own ? (d.accepted_risks_recorded || []) : (d.prefilled_accepted_risks || []);
    return {id: d.id, own, risksAs: risksAs || '', assignee: d.assignee || '', risks: risks.map(n => n.item),
            // a kept row posts its RECORDED form, so an edit elsewhere does not strip P, impact, denial (critic r4, 2026-10-04)
            recorded: Object.fromEntries(risks.map(n => [n.item, n])),
            // …the rest of the packet a revision carries whole (§12.3), its own STD-3 components among it — never
            // `risk_components`, which task_out serves as the SPLIT's (critic, 12-01); an engine not serving them sends none
            spec: {name: d.name || '', description: d.description || '', scope: d.scope || [],
                   ...'packet_risk_components' in d ? {risk_components: d.packet_risk_components || []} : {}},
            prefill: d.prefilled_accepted_risks || [],     // …the packet's, carried where the form edits the split's
            maxIt: d.max_iterations ?? null, deadline: localOf(d.deadline), answer: !!answer,
            crits: (d.criteria || []).map(asRead).filter(c => c.name)};   // what the form holds untouched: «changed» is against this
}

export async function openEdit({id, risks: risksAs, answer}) {
    const d = await task(id);
    Object.assign(edit, editState(d, risksAs, answer));
    $('edit-risks').hidden = !edit.risksAs;
    $('edit-risks-as').textContent = edit.risksAs;
    // …answering a challenge corrects the contract alone: the bound and the executor are a revision's, not the dispute's
    $('edit-title').textContent = answer ? 'Accept Challenge: the corrected contract' : 'Edit Node';
    $('edit-answer').hidden = !answer; $('edit-rest').hidden = !!answer;
    $('edit-criteria-rows').innerHTML = '';
    (d.criteria || []).forEach(addEditCriterion);
    // «changed» is measured against what the drawn rows read back, never a copy of that reading: measured against the
    // stored text, a criterion with a line break (which an <input> strips) read as changed on every Save (critic, 12-01)
    edit.crits = readCrits($('edit-criteria-rows'));
    $('edit-accepted_risks-list').innerHTML = '';
    edit.risks.forEach(addEditAcceptedRisk);
    $('edit-assignee').value = edit.assignee;
    $('edit-max-iterations').value = edit.maxIt ?? '';
    $('edit-deadline').value = edit.deadline;
    modal('edit-modal', true);
}
// a stored ISO moment as the datetime-local field reads it (local wall time, minutes)
const localOf = s => { if (!s) return ''; const t = new Date(String(s).includes('T') ? s : String(s).replace(' ', 'T'));
    return isNaN(t) ? '' : new Date(t - t.getTimezoneOffset() * 6e4).toISOString().slice(0, 16); };

// ONE ACT, ONE REVISION (§12.3, §12.5): what the issuer changed of the packet — criteria, its pre-filled risks, the bound
// (attempts, deadline) — goes as ONE `revise`, the whole contract carried with it; «he continues by a re-ASSIGN, raising
// the bound and changing criteria being one act» (§12.5): two verbs were two re-ASSIGNs, and the bound had no field at
// all, so an ESCALATED node's issuer could not raise it from the page (audit 12-01, W1, W12). The decomposer's own
// register is no revision (§9.2): it goes alone. A new executor is the one other act, sent only when named.
const moved = (e, form) => ({crits: JSON.stringify(form.criteria) !== JSON.stringify(e.crits),
                             risks: !!e.risksAs && JSON.stringify(form.riskItems) !== JSON.stringify(e.risks)});
// the whole contract as the form now holds it (§12.3): the packet's pre-fill is the form's list unless it edits the split's
const contract = (e, form) => ({...e.spec, criteria: form.criteria,
    accepted_risks: e.own || !e.risksAs ? e.prefill || [] : form.riskItems.map(i => e.recorded[i] || i)});

export function editActs(e, form) {
    const {crits: critsMoved, risks: risksMoved} = moved(e, form);
    const register = form.riskItems.map(i => e.recorded[i] || i);
    const maxIt = form.maxIt === '' ? null : Number(form.maxIt), boundMoved = maxIt !== (e.maxIt ?? null) && maxIt !== null;
    const deadlineMoved = !!form.deadline && form.deadline !== e.deadline;
    // …the issuer's pre-fill rides the revise that goes anyway (criteria or bound changed): one re-ASSIGN, never two. Alone,
    // or emptied, it goes by its own verb: `revise` refuses an emptied list as a deletion, so the last pre-filled risk could
    // not be removed by it (critic, 12-01) — emptied beside a bound change it is two acts, the engine admitting no one
    const rides = risksMoved && !e.own && register.length > 0 && (critsMoved || boundMoved || deadlineMoved);
    const contractMoved = critsMoved || rides;
    const out = [];
    // …the split's own register is no packet field: always its own verb (§9.2)
    // …emptied beside a criteria or bound change: the list goes first by its own verb, then the revise deletes nothing
    const emptied = risksMoved && !e.own && register.length === 0;
    if (risksMoved && (e.own || !contractMoved || emptied)) out.push(['edit_accepted_risks', {accepted_risks: register}]);
    if (contractMoved || boundMoved || deadlineMoved)
        out.push(['revise', {...contractMoved ? {spec: contract(e, form), expect_criteria: e.crits.map(c => c.name)} : {},
                             ...boundMoved ? {max_iterations: maxIt} : {}, ...deadlineMoved ? {deadline: iso(form.deadline)} : {}}]);
    if (form.assignee && form.assignee !== e.assignee) out.push(['reassign', {assignee: form.assignee}]);
    return out;
}

// THE DISPUTE'S POSITIVE CLOSURE CARRIES ITS NEW SPEC (§11.2, §11.3): ACCEPT_CHALLENGE installs the corrected contract as
// ASSIGN does, in one act, the executor asked again. Sent bare it re-offered the contract unchanged and the correction
// went as a separate revision — a re-ASSIGN that replaced the dispute unanswered (§12.10; audit 12-01, W5). The split's
// own register is no packet field: it goes by its verb, never in the answer.
export function answerActs(e, form) {
    const m = moved(e, form), changed = m.crits || (m.risks && !e.own);
    return [...m.risks && e.own ? [['edit_accepted_risks', {accepted_risks: form.riskItems.map(i => e.recorded[i] || i)}]] : [],
            ['signal', {signal: 'ACCEPT_CHALLENGE', ...changed ? {new_spec: contract(e, form)} : {}}]];
}

export async function submitEdit() {
    const form = {criteria: readCrits($('edit-criteria-rows')), riskItems: readList($('edit-accepted_risks-list')),
        assignee: $('edit-assignee').value.trim(), maxIt: $('edit-max-iterations').value.trim(), deadline: $('edit-deadline').value};
    const sends = edit.answer ? answerActs(edit, form) : editActs(edit, form);
    if (!sends.length) notice('Nothing changed — no revision sent.', 'ok');
    // the first refusal stops the rest
    for (const [tool, body] of sends)
        if (await act(post(`/api/run/${tool}`, {task_id: edit.id, ...body}), {what: 'Edit rejected', ok: null})) break;
    modal('edit-modal', false);
    await S.reload();
}

// ── Decompose: children, each with its own criteria and risks, and the parent's criteria mapped onto them ──
// …a re-admission maps onto the children standing too (§11.5): a criterion added to the node by a revision is flagged
// uncovered (CHECK-1, §12.10) and mapped onto a child at work, which only this form's options let the page do
const dec = {id: null, crits: [], standing: [], mapped: {}};
const childForms = () => [...document.querySelectorAll('.child-form')];
const STANDING = 's:';

// THE SPLIT AS THE FORM OPENS ON IT (pure, so a test runs the page's own reading). The ACTIVE children (§12.6): a settled
// one too — a criterion a DONE child covers stays on it (CHECK-1 reads the split's mappings), and moving it off covers
// around the child and consumes it (§12.14); listed only the live ones, a DONE child's criterion read «unmapped» and the
// page asked for exactly that move (audit 12-01, W2). Never an ABANDONED one: out of the plan, its pair stands on no
// active child, so preselected it was refused as sent and refused as unmapped — the split had no repair (critic, 12-01).
// The split's register as recorded, its own denial in the fields, sent back only if he changes it (W3).
export function decState(d) {
    const standing = (d.children || []).filter(k => k.state !== 'ABANDONED'), on = new Set(standing.map(k => k.id));
    const pairs = (d.criterion_mappings || []).filter(m => on.has(m.child_id));
    const register = d.accepted_risks_recorded || [], denial = register.find(r => r.denial) || {};
    return {id: d.id, crits: d.criteria || [], standing, pairs, register, components: d.risk_components || [],
            mapped: Object.fromEntries(pairs.map(m => [m.criterion_name, m.child_id])),
            denial: {p: denial.p == null ? '' : String(denial.p), why: denial.justification || ''}};
}

export async function openDecompose({id}) {
    const d = await task(id).catch(() => ({id}));
    Object.assign(dec, decState(d));
    $('dc-denial-p').value = dec.denial.p; $('dc-denial-why').value = dec.denial.why;
    $('decompose-children').innerHTML = '';
    addChildForm();
    modal('decompose-modal', true);
}

export function addChildForm() {
    const f = el('div', {className: 'child-form'});
    f.innerHTML = `
        <input placeholder="Subtask description" class="dc-desc">
        <input placeholder="Assignee" class="dc-assignee manual-only">
        <input type="datetime-local" class="dc-deadline"${frame('deadline')}>
        <button class="btn btn-sm btn-purple dc-ai" data-action="child-suggest">AI</button>
        <div class="dc-criteria-rows"></div>
        <button class="btn btn-sm btn-muted dc-add" data-action="child-criterion">+ criterion</button>
        <div class="dc-accepted_risks-rows"></div>
        <button class="btn btn-sm btn-muted dc-add" data-action="child-risk">+ accepted_risks</button>`;
    f.querySelector('.dc-desc').oninput = renderMappings;
    $('decompose-children').appendChild(f);
    renderMappings();
}
const childCriterion = (f, c) => critRow(f.querySelector('.dc-criteria-rows'), c, {width: '100px'});
export const addChildCriterion = (_, b) => childCriterion(b.closest('.child-form'));
export const addChildAcceptedRisk = (_, b) => listRow(b.closest('.child-form').querySelector('.dc-accepted_risks-rows'), 'accepted risk factor…');
export async function suggestChildCriteria(_, b) {
    const f = b.closest('.child-form');
    (await suggest(b, f.querySelector('.dc-desc').value.trim()) || []).forEach(c => childCriterion(f, c));
}

function renderMappings() {
    const box = $('decompose-mappings');
    if (!dec.crits.length) { box.innerHTML = ''; return; }
    const kept = Object.fromEntries([...box.querySelectorAll('select')].map(s => [s.dataset.crit, s.value]));
    const kids = [...dec.standing.map(k => [STANDING + k.id, (k.description || k.id).slice(0, 30) + (terminal(k.state) ? ` (${k.state.toLowerCase()})` : '')]),
                  ...childForms().map((f, i) => [String(i), (f.querySelector('.dc-desc').value || `Child ${i + 1}`).slice(0, 30)])];
    const at = c => kept[c.name] ?? (dec.mapped[c.name] ? STANDING + dec.mapped[c.name] : '');
    box.innerHTML = `<div class="section-title map-title">Criterion mappings (CHECK-1, joint sufficiency)</div>`
        + dec.crits.map(c => `<div class="crit-mapping"><span class="crit-name">${esc(c.name)}</span><select data-crit="${esc(c.name)}">`
            + `<option value="">— unmapped —</option>` + kids.map(([v, k]) =>
                `<option value="${esc(v)}"${at(c) === v ? ' selected' : ''}>${esc(k)}</option>`).join('')
            + `</select></div>`).join('');
}

// THE SPLIT AS ITS DECOMPOSER WROTE IT (§11.5): `forms` the part forms in their order, `picks` {criterion: the option chosen
// — `s:<id>` a standing child, a form's index, or '' none}, `d` what the split holds now (mapped, register, the denial the
// fields opened with), `denial` the fields now. → {body} or {error}.
// · A criterion maps to the part chosen for it, by that part's own form: indexes were over all forms while blank or
//   assignee-less ones were dropped, so a criterion landed on a part nobody chose (audit 12-01, W4); a part chosen for a
//   criterion and left incomplete is said, never dropped in silence.
// · The page gates nothing the engine admits (W2): an unmapped criterion is the admission's own Syntactic finding
//   (CHECK-1, §12.6), told by the engine's refusal, never a copy of it here, stricter than it.
// · The register goes only when changed, the recorded one with its denial replaced (W3): sent whole every time, one entry
//   overwrote the split's register — the log showed a register its decomposer never wrote (§9.2, Thm 11).
export function decomposeBody(forms, picks, d, denial, mode) {
    const parts = forms.map((f, i) => ({i, f, ok: !!f.desc && (mode || !!f.assignee)}));
    const chosen = new Set(Object.values(picks).filter(v => v !== '' && !v.startsWith(STANDING)).map(Number));
    const half = parts.filter(p => !p.ok && (chosen.has(p.i) || p.f.desc || p.f.assignee));
    if (half.length) return {error: `part ${half.map(p => p.i + 1).join(', ')} needs a description${mode ? '' : ' and an executor'} — `
        + 'fill it in or remove what was typed, so nothing is dropped unseen.'};
    const stamp = Date.now().toString(36), idOf = {};
    const children = parts.filter(p => p.ok).map(({i, f}) => ({task_id: idOf[i] = `c${stamp}-${i}`,
        spec: {description: f.desc, criteria: f.criteria, accepted_risks: f.risks},
        // under a mode the mode assigns every child and an `assignee=` is refused (tools.py del_by_mode): none is sent
        ...mode ? {} : {assignee: f.assignee}, deadline: f.deadline}));
    const mappings = Object.entries(picks).filter(([, v]) => v !== '')
        .map(([c, v]) => ({criterion_name: c, child_id: v.startsWith(STANDING) ? v.slice(STANDING.length) : idOf[+v]}));
    // …a criterion moved off its part takes that pair out (`unmap`): what is declared only ADDS to the coverage that
    // stands, so a re-pointed criterion stayed on the old part as well (critic, 12-01). Only the pair his select showed,
    // and only where he changed it: a criterion on two parts shows one, and the other stays (critic 3, 12-01).
    const unmap = Object.entries(picks).filter(([c, v]) => d.mapped[c] && v !== STANDING + d.mapped[c])
        .map(([c]) => ({criterion_name: c, child_id: d.mapped[c]}));
    const moved = unmap.length > 0 || mappings.some(m => d.mapped[m.criterion_name] !== m.child_id);
    const denialMoved = denial.p !== d.denial.p || denial.why !== d.denial.why;
    // …nothing to send says so: a press that did nothing read as a refusal unexplained
    if (!children.length && !moved && !denialMoved)
        return {error: 'Nothing to change: add a part, map a criterion onto another part, or change the split\'s risk.'};
    const p = parseFloat(denial.p);
    const register = denialMoved ? [...d.register.filter(r => !r.denial), {denial: true, p: isNaN(p) ? denial.p : p, justification: denial.why}] : null;
    // …with its STD-3 components: sent without them, the engine's Register emptied them (critic, 12-01)
    // …a DONE part left covering nothing is consumed (§12.14): said before the press, never found after it
    const left = new Set(unmap.map(m => m.child_id).filter(k => !mappings.some(m => m.child_id === k)
        && !(d.pairs || []).some(m => m.child_id === k && !unmap.some(u => u.criterion_name === m.criterion_name && u.child_id === k))));
    const consumes = (d.standing || []).filter(k => k.state === 'DONE' && left.has(k.id)).map(k => k.id);
    return {body: {parent_id: d.id, children, mappings, ...unmap.length ? {unmap} : {},
                   ...register ? {accepted_risks: register, risk_components: d.components || []} : {}},
            ...consumes.length ? {consumes} : {}};
}

export async function submitDecompose() {
    const forms = childForms().map(f => ({desc: f.querySelector('.dc-desc').value.trim(), criteria: readCrits(f),
        risks: readList(f.querySelector('.dc-accepted_risks-rows')), assignee: f.querySelector('.dc-assignee').value.trim(),
        deadline: iso(f.querySelector('.dc-deadline').value)}));
    const picks = Object.fromEntries([...$('decompose-mappings').querySelectorAll('select')].map(s => [s.dataset.crit, s.value]));
    const out = decomposeBody(forms, picks, dec, {p: $('dc-denial-p').value, why: $('dc-denial-why').value.trim()}, S.graph.mode?.mode);
    if (out.error) return notice(out.error, 'bad');
    if (out.consumes && !(await askInPage(`${esc(out.consumes.join(', '))} is DONE and will cover nothing: it is consumed, its pass `
        + 'stands but can no longer be reopened, and its checks leave this node\'s procedure. Move the criterion anyway?',
        {yes: 'Move it'}))) return;
    // …AND THE ENGINE'S OWN REFUSAL REACHES THE USER — a rejected plan closed the modal like an accepted one.
    // …signed by the session as the split's holder (§11.5), never by a name sent
    await act(post('/api/run/decompose', out.body), {ok: async () => { modal('decompose-modal', false); await S.reload(); }});
}
