"""Each ACCEPTED_RISKS register is edited by its own signer from the page (§9.2, §10.1, Inv-1, Inv-8): the packet's pre-fill
by the node's issuer, the split's register by its decomposer, one list per register the engine names the page's signer
for (`available_actions.registers`), each sent naming it. Decided on the record: a real node on an in-process engine, read
as the page reads it, the page's own functions under node, every body posted to its verb, the registers read back."""
import json

import pytest

import gfso.tools as T
from tests.support import REGISTER, criterion
from tests.test_the_mode_decides_who_holds_what import _engine
from tests.test_the_pages_moves_as_the_canon_has_them import (ME, a_part, edit_acts, edit_opened, mine, packet, read,
                                                             refused, register_items, send)


def a_part_split_by_its_executor(e):
    """`n`, issued by the person to exec-1 with one pre-filled risk, split by exec-1 into one part."""
    a_part(e, {"description": "goal", "criteria": [criterion("c", "it holds")], "accepted_risks": REGISTER[:1]})
    T.signal(e, "n", "ACCEPT", "exec-1")
    r = T.TOOLS["decompose"](e, "n", [{"task_id": "m", "covers": ["c"], "assignee": "exec-2",
                                       "spec": {"description": "m", "criteria": [criterion("mc", "m")]}}],
                             accepted_risks=REGISTER, agent="exec-1")
    e.wait_idle()
    assert not refused(r), r
    return e


def test_the_issuer_of_a_split_node_edits_his_packets_prefill_and_only_that(tmp_path):
    e = a_part_split_by_its_executor(_engine())
    d = read(e, "n")
    assert d["_registers"] == {"packet": ME, "split": "exec-1"}
    assert set(edit_opened(tmp_path, d, ME)["regs"]) == {"packet"}            # …the split's is its decomposer's, not his
    split_before = register_items(e, "n")
    acts = edit_acts(tmp_path, d, ME, riskItems=[REGISTER[0]["item"], "the vendor may change the format"])
    assert acts == [["edit_accepted_risks", {"accepted_risks": [d["prefilled_accepted_risks"][0],
                                                                "the vendor may change the format"], "register": "packet"}]]
    assert not any(map(refused, send(e, "n", acts))), acts
    assert [r.item for r in packet(e, "n").accepted_risks] == [REGISTER[0]["item"], "the vendor may change the format"]
    assert register_items(e, "n") == split_before


def test_its_decomposer_edits_the_splits_register_and_never_the_packets(tmp_path):
    e = a_part_split_by_its_executor(_engine())
    d = read(e, "n")
    assert set(edit_opened(tmp_path, d, "exec-1")["regs"]) == {"split"}
    assert edit_opened(tmp_path, d, "exec-2")["regs"] == {}                   # …a part's executor holds neither


@pytest.mark.parametrize("register", ["packet", "split"])
def test_one_who_holds_both_edits_each_by_its_own_list(tmp_path, register):
    e = _engine()
    T.TOOLS["create_task"](e, "r", {"description": "root", "criteria": [criterion("a", "A")],
                                    "accepted_risks": REGISTER[:1]}, assignee=ME)
    e.wait_idle()
    T.signal(e, "r", "ACCEPT", ME)
    T.TOOLS["decompose"](e, "r", [{"task_id": "k", "covers": ["a"], "assignee": "exec-1",
                                   "spec": {"description": "k", "criteria": [criterion("kc", "k")]}}],
                         accepted_risks=REGISTER)
    e.wait_idle()
    d = read(e, "r")
    assert mine(d, ME) == {"packet": ME, "split": ME}
    opened = edit_opened(tmp_path, d, ME)
    pre, split = [r.item for r in packet(e, "r").accepted_risks], [n["item"] for n in register_items(e, "r")]
    risks = {r: v["items"] for r, v in opened["regs"].items()}
    risks[register] = risks[register][1:] if register == "split" else risks[register] + ["one more factor"]
    form = {"criteria": [], "risks": risks, "assignee": opened["assignee"], "maxIt": str(opened["maxIt"] or ""),
            "deadline": opened["deadline"]}
    from tests.test_the_pages_moves_as_the_canon_has_them import call
    acts = call(tmp_path, "author.js", "editActs", {**opened, "crits": []}, form)
    assert [(t, b["register"]) for t, b in acts] == [("edit_accepted_risks", register)]
    assert not any(map(refused, send(e, "r", acts))), acts
    after_pre, after_split = [r.item for r in packet(e, "r").accepted_risks], [n["item"] for n in register_items(e, "r")]
    assert (after_pre == pre + ["one more factor"] and after_split == split) if register == "packet" \
        else (after_split == split[1:] and after_pre == pre)


# ── a revision of a BLOCKED node answers its block (§11.3, §15.5) ──

from tests.test_the_pages_moves_as_the_canon_has_them import TaskId, blocked, dep_records, revisions  # noqa: E402


@pytest.mark.parametrize("ticked, none, real", [([True], False, True), ([False], False, False), ([True], True, False)],
                         ids=["confirmed", "nothing-ticked", "none-ticked"])
def test_raising_a_blocked_nodes_bound_answers_its_block(tmp_path, ticked, none, real):
    e, waits = blocked(tmp_path)
    d = read(e, "k1")
    opened = edit_opened(tmp_path, d, ME)
    assert opened["blockedOn"] == ["k2"]
    acts = edit_acts(tmp_path, d, ME, maxIt=str((opened["maxIt"] or 3) + 4), block={"confirmed": ticked, "none": none})
    assert [t for t, _ in acts] == ["revise"]
    assert ("block_refuted" in acts[0][1]) is (not real) and ("block_sources" in acts[0][1]) is real
    was = revisions(e, "k1")
    assert not any(map(refused, send(e, "k1", acts))), acts
    assert revisions(e, "k1") == was + 1                                  # …one act: the bound and the block's answer
    [edge] = dep_records(e, "k2", "k1")
    assert not edge.provisional and edge.refuted is (not real)


def test_a_revision_of_a_node_not_blocked_carries_no_block_answer(tmp_path):
    e = a_part(_engine(), {"description": "goal", "criteria": [criterion("c", "it holds")]}, max_iterations=3)
    acts = edit_acts(tmp_path, read(e, "n"), ME, maxIt="5", block={"confirmed": [], "none": True})
    assert acts == [["revise", {"max_iterations": 5}]]


def test_the_panel_hands_the_form_the_registers_its_signer_holds(tmp_path):
    from tests.test_the_pages_moves_as_the_canon_has_them import run
    said = run(tmp_path, """const {S} = await import(page('state.js'));
const {myRegisters} = await import(page('panel.js'));
const {regsOf} = await import(page('author.js'));
S.tasks = []; S.graph = {nodes: [], parties: []}; S.me = {signs_as: ['user']};
const a = {registers: {packet: 'user', split: 'bob'}}, b = {registers: {packet: 'user', split: 'user'}};
say([myRegisters(a), regsOf(myRegisters(a)), myRegisters(b), regsOf(myRegisters(b)), myRegisters({}), regsOf('')]);""")
    assert said == ["packet=user", {"packet": "user"}, "packet=user;split=user", {"packet": "user", "split": "user"}, "", {}]


def blocked_with_a_prefill(tmp_path):
    """k1 BLOCKED on k2 (k2 DONE), its packet carrying one pre-filled risk — the issuer's to edit."""
    e, waits = blocked(tmp_path)
    T.TOOLS["edit_accepted_risks"](e, task_id="k1", accepted_risks=REGISTER[:1], register="packet")
    e.wait_idle()
    T.signal(e, "k1", "ACCEPT", "exec-1")
    T.signal(e, "k1", "BLOCK", "exec-1", reason="waits on the parser", blocker_task_ids=["k2"])
    e.wait_idle()
    assert e.graph.get_task(TaskId("k1")).state.name == "BLOCKED" and len(packet(e, "k1").accepted_risks) == 1
    return e


@pytest.mark.parametrize("risks, more", [([REGISTER[0]["item"], "one more factor"], {}), ([], {}), ([], {"maxIt": "9"})],
                         ids=["prefill-added", "prefill-emptied", "emptied-and-bound"])
def test_every_packet_change_of_a_blocked_node_carries_the_blocks_answer(tmp_path, risks, more):
    e = blocked_with_a_prefill(tmp_path)
    acts = edit_acts(tmp_path, read(e, "k1"), ME, riskItems=risks, block={"confirmed": [False], "none": True}, **more)
    assert acts[0][0] == "revise" and acts[0][1]["block_refuted"] is True     # …the first re-ASSIGN answers the block
    assert not any(map(refused, send(e, "k1", acts))), acts
    assert [r.item for r in packet(e, "k1").accepted_risks] == risks
    if more:
        assert e.graph.get_task(TaskId("k1")).max_iterations == 9
    refuted = [x for x in dep_records(e, "k2", "k1") if x.discovered]
    assert refuted and all(x.refuted and not x.provisional for x in refuted)


def test_a_revision_re_attributes_a_block_to_the_node_it_really_waited_on(tmp_path):
    from tests.test_the_pages_moves_as_the_canon_has_them import a_split, done
    e = a_split(_engine(), crits=("a", "b", "c"), kids=(("k1", ("a",)), ("k2", ("b",)), ("k3", ("c",))))
    T.signal(e, "k1", "ACCEPT", "exec-1")
    assert T.signal(e, "k1", "BLOCK", "exec-1", reason="waits on the parser", blocker_task_ids=["k2"]).get("accepted")
    e.wait_idle()
    d = read(e, "k1")
    acts = edit_acts(tmp_path, d, ME, maxIt="7", block={"confirmed": [False], "none": False, "others": ["k3"]})
    assert acts[0][0] == "revise" and acts[0][1]["block_sources"] == ["k3"]
    assert not any(map(refused, send(e, "k1", acts))), acts
    [k2] = [x for x in dep_records(e, "k2", "k1") if x.discovered]
    assert k2.refuted                                                        # …the one it named, refuted
    assert [x for x in dep_records(e, "k3", "k1") if not x.refuted]          # …the one it really waited on, standing


def test_a_prefill_change_of_a_blocked_node_carries_its_checks_as_recorded(tmp_path):
    """The revise a pre-fill change rides on a BLOCKED node carries the criteria as recorded: read back through the form's
    single-line inputs, a multi-line check lost its line breaks under the same probe id (critic, 12-02)."""
    e, _ = blocked(tmp_path)
    multi = {"name": "k1c", "description": "k1 holds" + chr(10) + "on two lines",
             "check": [{"behaviour": "k1 answers", "command": "./k1; echo rc=$?", "expect": "k1" + chr(10) + "rc=0", "exact": True}]}
    T.TOOLS["revise"](e, task_id="k1", spec={"description": "k1", "name": "K1", "criteria": [multi], "accepted_risks": REGISTER[:1],
                                              "scope": [], "risk_components": []}, agent=ME)
    e.wait_idle()
    T.signal(e, "k1", "ACCEPT", "exec-1")
    T.signal(e, "k1", "BLOCK", "exec-1", reason="waits on the parser", blocker_task_ids=["k2"])
    e.wait_idle()
    before = packet(e, "k1").criteria
    acts = edit_acts(tmp_path, read(e, "k1"), ME, riskItems=[REGISTER[0]["item"], "one more factor"])
    assert acts[0][0] == "revise"
    assert not any(map(refused, send(e, "k1", acts))), acts
    after = packet(e, "k1").criteria
    assert [(c.description, [p.expect for p in c.check]) for c in after] == [(c.description, [p.expect for p in c.check]) for c in before]


def test_the_block_question_is_read_by_the_ids_it_is_drawn_with(tmp_path):
    from tests.test_the_pages_moves_as_the_canon_has_them import run
    said = run(tmp_path, """const {blockRows, blockRead} = await import(page('author.js'));
const html = blockRows(['k2', 'k3'], w => w.toUpperCase());
const box = {}; for (const m of html.matchAll(/<input ([^>]*)>/g)) { const id = m[1].match(/id="([^"]+)"/)[1];
    box[id] = {checked: / checked/.test(m[1]), value: ''}; }
box['eb-dep-1'].checked = false; box['eb-others'].value = 'K4';
say([Object.keys(box), blockRead(['k2', 'k3'], id => box[id], [{id: 'k4', name: 'K4'}])]);""")
    assert said == [["eb-dep-0", "eb-dep-1", "eb-none", "eb-others"], {"confirmed": [True, False], "none": False, "others": ["k4"]}]


def drawn_and_read(tmp_path, crits, typed):
    """The page's own `readCrits` over the rows `critRow` drew from `crits`, each <input> holding its value as a browser does
    (CR and LF stripped), `typed` = {criterion: {field: value}} typed over them."""
    from tests.test_the_pages_moves_as_the_canon_has_them import run
    return run(tmp_path, r"""const {readCrits} = await import(page('forms.js'));
const crits = %s, typed = %s, PROBE = ['behaviour', 'command', 'expect', 'procedure'];
const inp = v => ({value: String(v ?? '').replace(/[\r\n]/g, '')});
const rows = crits.map(c => { const t = typed[c.name] || {};
    const probes = (c.check || []).map(p => ({_was: p, querySelectorAll: () => PROBE.map(k => inp(p[k]))}));
    const pair = [inp(t.name ?? c.name), inp(t.description ?? c.description)];
    return {_was: c, querySelectorAll: s => s === '.probe-row' ? probes : pair}; });
say(readCrits({querySelectorAll: () => rows}));""" % (json.dumps(crits), json.dumps(typed)))


def test_an_edit_of_one_criterion_keeps_every_other_as_recorded(tmp_path):
    """Changing one criterion re-sends the whole list (§12.3): read back through single-line inputs, the others lost their line
    breaks — a revision of criteria he never touched under his name (Inv-1). A field left as drawn reads back as recorded."""
    e = _engine()
    multi = {"name": "b", "description": "b holds" + chr(10) + "on two lines",
             "check": [{"behaviour": "b answers", "command": "./b; echo rc=$?", "expect": "b" + chr(10) + "rc=0", "exact": True}]}
    T.TOOLS["create_task"](e, "r", {"description": "root", "criteria": [criterion("a", "A"), multi]}, assignee=ME)
    e.wait_idle()
    d = read(e, "r")
    form = drawn_and_read(tmp_path, d["criteria"], {"a": {"description": "A, now stricter"}})
    acts = edit_acts(tmp_path, d, ME, criteria=form)
    assert acts[0][0] == "revise", acts
    assert not any(map(refused, send(e, "r", acts))), acts
    after = {c.name: c for c in packet(e, "r").criteria}
    assert after["a"].description == "A, now stricter"
    assert after["b"].description == multi["description"]
    assert [p.expect for p in after["b"].check] == [multi["check"][0]["expect"]]
