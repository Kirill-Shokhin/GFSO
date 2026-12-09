// Authoring contracts: a revision of a node (Edit) and a split into children (Decompose); their rows are forms.js.
import {$, el, esc} from './dom.js';
import {task, post} from './api.js';
import {S} from './state.js';
import {notice, act, askInPage} from './overlays.js';
import {frame} from './hints.js';
import {critRow, listRow, readCrits, readList, iso, suggest, asRead} from './forms.js';
import {terminal} from './vocab.js';
import {nodesNamed} from './acts.js';

const modal = (id, on) => $(id).classList.toggle('active', on);
export const closeModal = ({modal: id}) => modal(id, false);

// ── Edit: a revision (RMW over edit_criteria / edit_accepted_risks / reassign) ──
const edit = {id: null, assignee: '', crits: [], regs: {}};
export const addEditCriterion = c => critRow($('edit-criteria-rows'), c, {cls: 'ec'});
// TWO REGISTERS, EACH ITS OWN SIGNER (§9.2, §10.1): the packet's pre-filled ACCEPTED_RISKS is its issuer's, the split's
// register its decomposer's (the node's Del) — one list per register the engine names this page's signer for
// (`available_actions.registers`), each sent naming it. One list whose register the page guessed left the issuer of a node
// a person executes over a split no move for his own pre-fill (audit 12-02, item 1)
const REGS = ['packet', 'split'];
const regList = r => $(`edit-risks-${r}-list`);
export const addEditAcceptedRisk = (r, value) => listRow(regList(r), 'excluded factor…', value);
// `registers` as the panel hands it over in a data attribute: «packet=user;split=ui-draft»
export const regsOf = s => Object.fromEntries(String(s || '').split(';').map(x => x.split('=')).filter(([r, n]) => REGS.includes(r) && n));

// THE FORM AS IT OPENS ON THE NODE `d` (pure, so a test runs the page's own reading), `regs` the registers this page signs,
// {register: signer}: each list as recorded — a kept row posts its RECORDED form, so an edit elsewhere does not strip P,
// impact, denial (critic r4, 2026-10-04).
export function editState(d, regs, answer) {
    const listed = {packet: d.prefilled_accepted_risks || [], split: d.accepted_risks_recorded || []};
    return {id: d.id, assignee: d.assignee || '',
            regs: Object.fromEntries(REGS.filter(r => r in (regs || {})).map(r => [r, {as: regs[r], items: listed[r].map(n => n.item),
                                                                                  recorded: Object.fromEntries(listed[r].map(n => [n.item, n]))}])),
            // …the rest of the packet a revision carries whole (§12.3), its own STD-3 components among it — never
            // `risk_components`, which task_out serves as the SPLIT's (critic, 12-01); an engine not serving them sends none
            spec: {name: d.name || '', description: d.description || '', scope: d.scope || [],
                   ...'packet_risk_components' in d ? {risk_components: d.packet_risk_components || []} : {}},
            prefill: d.prefilled_accepted_risks || [],     // …the packet's, carried whole where this page does not edit it
            maxIt: d.max_iterations ?? null, deadline: localOf(d.deadline), answer: !!answer,
            // …the block a BLOCKED node is under, what it named: a revision answers it in the same act (§15.5)
            blockedOn: d.state === 'BLOCKED' ? d.blocked_by?.waits_on || [] : [],
            crits: (d.criteria || []).map(asRead).filter(c => c.name),   // what the form holds untouched: «changed» is against this
            // …and the criteria as RECORDED, carried by a revision that changes none of them: the rows' reading strips line
            // breaks (an <input>), and a pre-fill or bound change rewrote every multi-line check it rode with (critic, 12-02)
            stored: d.criteria || []};
}

export async function openEdit({id, regs, answer}) {
    const d = await task(id);
    Object.assign(edit, editState(d, regsOf(regs), answer));
    for (const r of REGS) {
        $(`edit-risks-${r}`).hidden = !edit.regs[r];
        $(`edit-risks-${r}-as`).textContent = edit.regs[r]?.as || '';
        regList(r).innerHTML = '';
        (edit.regs[r]?.items || []).forEach(v => addEditAcceptedRisk(r, v));
    }
    // …answering a challenge corrects the packet, every field of it (§11.3, §12.3); the split's own register is none of it
    $('edit-title').textContent = answer ? 'Accept Challenge: the corrected contract' : 'Edit Node';
    $('edit-answer').hidden = !answer;
    if (answer) $('edit-risks-split').hidden = true;
    $('edit-criteria-rows').innerHTML = '';
    (d.criteria || []).forEach(addEditCriterion);
    // «changed» is measured against what the drawn rows read back, never a copy of that reading: measured against the
    // stored text, a criterion with a line break (which an <input> strips) read as changed on every Save (critic, 12-01)
    edit.crits = readCrits($('edit-criteria-rows'));
    $('edit-assignee').value = edit.assignee;
    $('edit-max-iterations').value = edit.maxIt ?? '';
    $('edit-deadline').value = edit.deadline;
    $('edit-block').hidden = !edit.blockedOn.length;
    $('edit-block-rows').innerHTML = blockRows(edit.blockedOn, w => S.tasks?.find(t => t.id === w)?.name || w);
    modal('edit-modal', true);
}
// a stored ISO moment as the datetime-local field reads it (local wall time, minutes)
const localOf = s => { if (!s) return ''; const t = new Date(String(s).includes('T') ? s : String(s).replace(' ', 'T'));
    return isNaN(t) ? '' : new Date(t - t.getTimezoneOffset() * 6e4).toISOString().slice(0, 16); };

// what the form changed: criteria, and each register it holds; a register's list as sent, its kept rows in recorded form
const kept = (e, form, r) => (form.risks?.[r] || []).map(i => e.regs[r].recorded[i] || i);
const moved = (e, form) => ({crits: JSON.stringify(form.criteria) !== JSON.stringify(e.crits),
    ...Object.fromEntries(REGS.map(r => [r, !!e.regs[r] && JSON.stringify(form.risks?.[r] || []) !== JSON.stringify(e.regs[r].items)]))});
// the whole contract as the form now holds it (§12.3): the packet's pre-fill as the form holds it where it edits it
// THE BLOCK'S QUESTION, drawn and read by one pair of ids (pure, so a test ties the two halves)
export const blockRows = (waits, name) => waits.map((w, i) => `<label class="act-check"><input type="checkbox" id="eb-dep-${i}" checked> `
        + `${esc(name(w))}</label>`).join('')
    + `<label class="act-check"><input type="checkbox" id="eb-none"> none was a real prerequisite (the cause was outside the graph)</label>`
    + `<input id="eb-others" class="act-field" placeholder="or the nodes it really waited on, by id or name, comma-separated">`;
export const blockRead = (waits, el, tasks) => ({confirmed: waits.map((w, i) => !!el('eb-dep-' + i)?.checked), none: !!el('eb-none')?.checked,
    others: nodesNamed(el('eb-others')?.value, tasks)});
const contract = (e, form, asIs = false) => ({...e.spec, criteria: moved(e, form).crits ? form.criteria : e.stored || form.criteria,
    accepted_risks: e.regs.packet && !asIs ? kept(e, form, 'packet') : e.prefill});
// A REVISION OF A BLOCKED NODE ANSWERS ITS BLOCK (§11.3, §15.5): the prerequisites it named that were real confirmed, the rest
// refuted, or none real; sent bare, the block's records closed unanswered and still counted in q_Dep (audit 12-02, item 2).
// None ticked is «none was real», never an empty list, which the door reads as «not given» (critic, 12-01)
// …and re-attributed (`others`: nodes it truly waited on that it did not name), the whole set as the door takes it — the
// named ones not ticked refuted (critic, 12-02: «re-attributed» was in the criterion and not on the form)
export const blockAnswer = (waits, confirmed = [], none = false, others = []) => { if (!waits.length) return {};
    const real = [...new Set([...waits.filter((w, i) => confirmed[i]), ...others])];
    return none || !real.length ? {block_refuted: true} : {block_sources: real}; };
const send = (e, form, r) => ['edit_accepted_risks', {accepted_risks: kept(e, form, r), register: r}];

// the bound as the form moved it — attempts, deadline — and the executor it names: what a revision and an acceptance both take
const boundOf = (e, form) => { const maxIt = form.maxIt === '' ? null : Number(form.maxIt);
    return {...maxIt !== null && maxIt !== (e.maxIt ?? null) ? {max_iterations: maxIt} : {},
            ...form.deadline && form.deadline !== e.deadline ? {deadline: iso(form.deadline)} : {}}; };
const handedTo = (e, form) => form.assignee && form.assignee !== e.assignee ? {assignee: form.assignee} : {};

// ONE ACT, ONE REVISION (§12.3, §12.5): what the issuer changed of the packet — criteria, its pre-filled risks, the bound
// (attempts, deadline) — goes as ONE `revise`, the whole contract carried with it; «he continues by a re-ASSIGN, raising
// the bound and changing criteria being one act» (§12.5): two verbs were two re-ASSIGNs, and the bound had no field at
// all, so an ESCALATED node's issuer could not raise it from the page (audit 12-01, W1, W12). The split's register is no
// revision (§9.2): it goes alone, by its verb. A new executor is the one other act, sent only when named.
export function editActs(e, form) {
    const m = moved(e, form), pre = kept(e, form, 'packet'), bound = boundOf(e, form), boundMoved = Object.keys(bound).length > 0;
    // …the pre-fill rides the revise that goes anyway (criteria or bound changed): one re-ASSIGN, never two. Alone, or
    // emptied, it goes by its own verb first: `revise` refuses an emptied list as a deletion (critic, 12-01).
    // ON A BLOCKED NODE the first re-ASSIGN is the one that may answer its block (it leaves BLOCKED): every packet change goes
    // by the revise carrying the answer — an emptied pre-fill after it, the revise carrying the pre-fill as it stands; first
    // by its own verb, the block closed unanswered and the revise after it was refused off BLOCKED (critic, 12-02)
    const blocked = (e.blockedOn || []).length > 0;
    const rides = m.packet && pre.length > 0 && (m.crits || boundMoved || blocked);
    const emptiedAfter = m.packet && !pre.length && blocked;
    const contractMoved = m.crits || rides || emptiedAfter;
    const revise = contractMoved || boundMoved ? [['revise', {
        ...contractMoved ? {spec: contract(e, form, emptiedAfter), expect_criteria: e.crits.map(c => c.name)} : {},
        ...bound,
        ...blockAnswer(e.blockedOn || [], form.block?.confirmed, form.block?.none, form.block?.others)}]] : [];
    const alone = m.packet && !rides ? [send(e, form, 'packet')] : [];
    const out = [...m.split ? [send(e, form, 'split')] : [], ...emptiedAfter ? [...revise, ...alone] : [...alone, ...revise]];
    const named = handedTo(e, form);
    if (named.assignee) out.push(['reassign', named]);
    return out;
}

// THE DISPUTE'S POSITIVE CLOSURE CARRIES ITS NEW SPEC (§11.2, §11.3): ACCEPT_CHALLENGE installs the corrected contract as
// ASSIGN does, in one act, the executor asked again. Sent bare it re-offered the contract unchanged and the correction
// went as a separate revision — a re-ASSIGN that replaced the dispute unanswered (§12.10; audit 12-01, W5). Every
// packet field the form moved rides the answer; the split's own register is no packet field and is not offered here.
export function answerActs(e, form) {
    const m = moved(e, form);
    return [['signal', {signal: 'ACCEPT_CHALLENGE', ...m.crits || m.packet ? {new_spec: contract(e, form)} : {},
        ...boundOf(e, form), ...handedTo(e, form)}]];
}

export async function submitEdit() {
    const form = {criteria: readCrits($('edit-criteria-rows')),
        risks: Object.fromEntries(REGS.filter(r => edit.regs[r]).map(r => [r, readList(regList(r))])),
        assignee: $('edit-assignee').value.trim(), maxIt: $('edit-max-iterations').value.trim(), deadline: $('edit-deadline').value,
        block: blockRead(edit.blockedOn, $, S.tasks || [])};
    if (form.block.others.some(x => x === null)) return notice('a node named is not in this graph — name each by its id or its exact name', 'bad');
    const sends = edit.answer ? answerActs(edit, form) : editActs(edit, form);
    if (!sends.length) notice('Nothing changed — no revision sent.', 'ok');
    // …a move as a signal is (main.js S.afterMove): its node's panel and the graph read once
    const sent = Date.now(); S.ownMove = edit.id; S.ownParts = [];
    // the first refusal stops the rest
    for (const [tool, body] of sends)
        if (await act(post(`/api/run/${tool}`, {task_id: edit.id, ...body}), {what: 'Edit rejected', ok: null})) break;
    modal('edit-modal', false);
    await S.afterMove(edit.id, sent);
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
        // under a mode the mode assigns every child and an `assignee=` is refused (Engine.del_by_mode): none is sent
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
    // …its new parts' own lines and transitions are this move's too: each read the graph again (critic, 12-04)
    const sent = Date.now(); S.ownMove = dec.id; S.ownParts = out.body.children.map(c => c.task_id);
    await act(post('/api/run/decompose', out.body), {ok: async () => { modal('decompose-modal', false); await S.afterMove(dec.id, sent); }});
}
