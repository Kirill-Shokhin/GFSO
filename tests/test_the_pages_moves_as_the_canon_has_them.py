"""The page's moves as the canon has them (engineering's canon audit of 2026-12-01, «The fourth pass»): what the page
sends for Edit, Decompose, BLOCK, RESOLVE_BLOCK and DELIVER is the act the canon names, nothing the engine admits is
refused by the page, and nothing is sent that rewrites a record the person did not change.

Each case is decided on the RECORD: a real node on an in-process engine, read as the page reads it (`/api/tasks/{id}`),
the page's input built from that read the way `openEdit` / `openDecompose` / the act forms build it, the page's own
function run under node (tests/page_in_node.mjs), every body it sends posted to the verb the page posts it to, and the
node, its split, its register, its mappings and its Dep records read back after.

Not here: W16's engine half (not built); W8-W15 are what the page says, read as text below. How the
forms look is the person's acceptance, not this."""
import json
import shutil
import tempfile
import subprocess
from datetime import datetime
from pathlib import Path

import pytest

import gfso.tools as T
from gfso.config import caller_id
from gfso.core.types import TaskId, register_of
from tests.support import REGISTER, criterion, instrument_passes
from tests.engines import _engine

HERE = Path(__file__).resolve().parent
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="the page's modules run under node")


# ── the page, under node ──

def run(tmp_path, body):
    script = tmp_path / "case.mjs"
    script.write_text(f"import {{page, say}} from {json.dumps((HERE / 'page_in_node.mjs').as_uri())};\n{body}\n",
                      encoding="utf-8")
    out = subprocess.run(["node", str(script)], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout.strip().splitlines()[-1])


def call(tmp_path, module, fn, *args):
    return run(tmp_path, f"const {{{fn}}} = await import(page({json.dumps(module)}));\n"
                         f"say({fn}({', '.join(json.dumps(a) for a in args)}));")


# ── what the page reads (`/api/tasks/{id}`, `/api/tasks`), and its forms as they open on it ──

def read(e, tid):
    """The node as `task(id)` serves it: the tool door's read with its direct children (server.get_task)."""
    return {**T.get_task(e, tid), "children": [T.task_out(c, e, plan=False) for c in e.graph.get_children(TaskId(tid))],
            # …and the registers the node has with each one's signer, as the panel reads them (`/actions?role=*`)
            "_registers": T.available_actions(e, tid, "*").get("registers") or {}}




FIELDS = ("behaviour", "command", "expect", "procedure")


def back(v):
    """A field nobody typed in, as `readCrits` reads it: the recorded text itself, though the single-line <input> holds it
    with CR and LF stripped (forms.js `back`; the page's own reading over such inputs: test_the_page_edits_each_register)."""
    return "" if v is None else str(v)


def untouched(c):
    """`readCrits` over the row `critRow` drew from `c`, nobody typing in it: the input's own sanitizing modelled here,
    independently of the page's stand-in `asRead` (Edit's baseline), and the rows kept by the page's own `keptRow`
    (`readProbes`), so a page dropping a check the engine pins is seen."""
    probes = [{**p, **{k: back(p.get(k)) for k in FIELDS}} for p in c.get("check") or []]
    pairs = json.dumps([[p, w] for p, w in zip(probes, c.get("check") or [])])
    kept = run(Path(tempfile.mkdtemp()), "const {keptRow} = await import(page('forms.js'));"
                                         f"say({pairs}.filter(([p, w]) => keptRow(p, w)).map(([p]) => p));")
    return {**c, "name": back(c["name"]), "description": back(c.get("description")), "check": kept}


def local_of(s):
    """author.js `localOf`: a stored moment as the datetime-local field shows it."""
    if not s:
        return ""
    t = datetime.fromisoformat(str(s).replace(" ", "T").replace("Z", "+00:00"))
    return (t.astimezone() if t.tzinfo else t).strftime("%Y-%m-%dT%H:%M")


def mine(d, risks_as):
    """The registers the panel hands the form: those the engine names `risks_as` the signer of (`myRegisters`)."""
    return {r: n for r, n in d["_registers"].items() if n == risks_as}


def edit_opened(tmp_path, d, risks_as, answer=False):
    """`edit` as `openEdit` fills it from `d`: the page's own `editState`."""
    return call(tmp_path, "author.js", "editState", d, mine(d, risks_as), answer)


def typed_risks(e, riskItems):
    """The lists as the form holds them, `riskItems` typed into the register the signer means — the split's where he holds
    it, else the packet's (the engine's `register_meant` for one who signs both)."""
    risks = {r: v["items"] for r, v in e["regs"].items()}
    if riskItems is not None:
        risks["split" if "split" in risks else "packet"] = riskItems
    return risks


def edit_acts(tmp_path, d, risks_as, riskItems=None, **typed):
    """What submitEdit sends: the form as it opened, `typed` changed in it."""
    e = edit_opened(tmp_path, d, risks_as)
    form = {"criteria": [untouched(c) for c in d.get("criteria") or []], "risks": typed_risks(e, riskItems),
            "assignee": e["assignee"], "maxIt": "" if e["maxIt"] is None else str(e["maxIt"]), "deadline": e["deadline"], **typed}
    return call(tmp_path, "author.js", "editActs", e, form)


def dec_opened(tmp_path, d):
    """`dec` as `openDecompose` fills it from `d`: the page's own `decState`."""
    return call(tmp_path, "author.js", "decState", d)


def picks_opened(dec):
    """Each criterion's select as `renderMappings` sets it: its standing child, or unmapped."""
    return {c["name"]: "s:" + dec["mapped"][c["name"]] if c["name"] in dec["mapped"] else "" for c in dec["crits"]}


def decompose_out(tmp_path, d, forms, mode=None, denial=None, **picked):
    dec = dec_opened(tmp_path, d)
    return call(tmp_path, "author.js", "decomposeBody", forms, {**picks_opened(dec), **picked}, dec,
                denial or dec["denial"], mode)


def refused(r):
    return isinstance(r, dict) and (r.get("error") or r.get("refused") or r.get("accepted") is False)


def send(e, tid, acts):
    """submitEdit: each act posted to its verb, the first refusal stopping the rest."""
    out = []
    for tool, body in acts:
        out.append(r := T.TOOLS[tool](e, task_id=tid, **({"source": ME} if tool == "signal" else {}), **body))
        e.wait_idle()
        if refused(r):
            break
    return out


def admitted(e, body):
    r = T.TOOLS["decompose"](e, **body)
    e.wait_idle()
    assert not refused(r), r
    return r


# ── nodes on a live engine ──

ME = caller_id()
FORM = {"desc": "", "criteria": [], "risks": [], "assignee": "", "deadline": None}
packet = lambda e, t: e.graph.get_task(TaskId(t)).spec
mapped = lambda e, t: sorted((m["criterion_name"], m["child_id"]) for m in T.get_task(e, t)["criterion_mappings"])


def a_part(e, packet_spec, max_iterations=None):
    """`n`, a part of the person's root, issued by him to exec-1 under the packet `packet_spec`."""
    T.TOOLS["create_task"](e, "r", {"description": "root", "criteria": [criterion("g", "G holds")]}, assignee=ME)
    e.wait_idle()
    T.signal(e, "r", "ACCEPT", ME)
    admitted(e, {"parent_id": "r", "accepted_risks": REGISTER,
                 "children": [{"task_id": "n", "covers": ["g"], "assignee": "exec-1", "spec": packet_spec,
                               **({"max_iterations": max_iterations} if max_iterations else {})}]})
    return e


def a_split(e, crits=("a", "b"), kids=(("k1", ("a",)), ("k2", ("b",))), components=None, executors=("exec-1", "exec-2")):
    """The person's root `r` split by him into `kids`, each covering its criteria, issued to `executors` in turn; with
    STD-3 `components`, the register's first entry is their statistical one."""
    T.TOOLS["create_task"](e, "r", {"description": "root", "criteria": [criterion(c, c.upper()) for c in crits]},
                           assignee=ME)
    e.wait_idle()
    T.signal(e, "r", "ACCEPT", ME)
    reg = ([{**REGISTER[0], "component": components[0], "predictability": "STATISTICAL"}] + REGISTER[1:]
           if components else REGISTER)
    admitted(e, {"parent_id": "r", "accepted_risks": reg, **({"risk_components": components} if components else {}),
                 "children": [{"task_id": k, "covers": list(cov), "assignee": executors[i % len(executors)],
                               "spec": {"description": k, "name": k.upper(), "criteria": [criterion(k + "c", k)]}}
                              for i, (k, cov) in enumerate(kids)]})
    return e


def done(e, k):
    w = str(e.graph.get_task(TaskId(k)).assignee)
    T.signal(e, k, "ACCEPT", w)
    T.signal(e, k, "DELIVER", w, result=f"ran the {k} check: {k} holds")
    e.wait_idle()
    instrument_passes(e, TaskId(k))
    e.wait_idle()
    T.signal(e, k, "PASS", ME)
    e.wait_idle()
    assert e.graph.get_task(TaskId(k)).state.name == "DONE"


def register_items(e, t):
    return [n.to_dict() for n in register_of(e.graph.get_task(TaskId(t))).items]


def dep_records(e, producer, consumer):
    """Every Dep record of the pair, a refuted one too (`dep_edges` leaves those out: they ask nothing)."""
    return [x for x in e.graph._storage.get_dep_edges() if (str(x.from_id), str(x.to_id)) == (producer, consumer)]


def with_criterion_c(e):
    """`r` revised by the person to carry a new criterion `c`, flagged uncovered until a split maps it (§12.10)."""
    r = T.TOOLS["revise"](e, "r", spec={"description": "root", "criteria": read(e, "r")["criteria"] + [criterion("c", "C")],
                                        "accepted_risks": []})
    e.wait_idle()
    assert not refused(r), r
    return e


# ── W1, W12: one revise per Edit, the bound in it ──

def test_the_bound_alone_is_one_revise_the_engine_admits(tmp_path):
    e = a_part(_engine(), {"description": "goal", "criteria": [criterion("c", "it holds")]})
    before = packet(e, "n")
    opened = edit_opened(tmp_path, read(e, "n"), ME)            # …the form opens on the bound that stands
    assert opened["maxIt"] == e.graph.get_task(TaskId("n")).max_iterations and opened["deadline"]
    assert edit_acts(tmp_path, read(e, "n"), ME) == []
    acts = edit_acts(tmp_path, read(e, "n"), ME, maxIt="7")
    assert acts == [["revise", {"max_iterations": 7}]]
    assert not any(map(refused, send(e, "n", acts)))
    assert e.graph.get_task(TaskId("n")).max_iterations == 7 and packet(e, "n") == before
    # …the deadline alone, the same
    acts = edit_acts(tmp_path, read(e, "n"), ME, deadline="2031-03-04T05:06")
    assert [t for t, _ in acts] == ["revise"] and set(acts[0][1]) == {"deadline"}
    assert not any(map(refused, send(e, "n", acts)))
    assert read(e, "n")["deadline"] and local_of(read(e, "n")["deadline"]) == "2031-03-04T05:06"
    assert packet(e, "n") == before


def test_an_escalated_nodes_issuer_raises_its_bound_from_the_edit_form(tmp_path):
    e = a_part(_engine(), {"description": "goal", "criteria": [criterion("c", "it holds")]}, max_iterations=1)
    T.signal(e, "n", "ACCEPT", "exec-1")
    for _ in range(6):
        if e.graph.get_task(TaskId("n")).state.name == "ESCALATED":
            break
        T.signal(e, "n", "DELIVER", "exec-1", result="ran the check for c: it holds")
        e.wait_idle()
        if e.graph.get_task(TaskId("n")).state.name == "VALIDATING":
            T.signal(e, "n", "FAIL", ME, failed_criteria=["c"], reason="c does not hold on the second run")
            e.wait_idle()
    assert e.graph.get_task(TaskId("n")).state.name == "ESCALATED"
    d = read(e, "n")
    acts = edit_acts(tmp_path, d, ME, maxIt=str(d["max_iterations"] + 3))
    assert acts == [["revise", {"max_iterations": d["max_iterations"] + 3}]]
    assert not any(map(refused, send(e, "n", acts)))
    t = e.graph.get_task(TaskId("n"))
    assert t.max_iterations == d["max_iterations"] + 3 and t.state.name != "ESCALATED"


def test_criteria_and_bound_together_are_one_revise_and_nothing_changed_sends_nothing(tmp_path):
    e = a_part(_engine(), {"description": "goal", "criteria": [criterion("c", "it holds")],
                           "accepted_risks": [REGISTER[0]], "scope": ["no gui"]})
    d = read(e, "n")
    assert edit_acts(tmp_path, d, ME) == []
    new = {**untouched(d["criteria"][0]), "description": "it holds, measured"}
    acts = edit_acts(tmp_path, d, ME, criteria=[new], maxIt="5")
    assert [t for t, _ in acts] == ["revise"]
    assert not any(map(refused, send(e, "n", acts)))
    t = e.graph.get_task(TaskId("n"))
    assert [c.description for c in t.spec.criteria] == ["it holds, measured"] and t.max_iterations == 5
    # …a new executor alone is the one other act
    acts = edit_acts(tmp_path, read(e, "n"), ME, assignee="exec-2")
    assert acts == [["reassign", {"assignee": "exec-2"}]]
    assert not any(map(refused, send(e, "n", acts)))
    assert str(e.graph.get_task(TaskId("n")).assignee) == "exec-2"


# ── critic, 12-01: an Edit of the criteria carries the packet whole, never the split's components ──

def edit_the_criterion(tmp_path, packet_spec):
    e = a_part(_engine(), packet_spec)
    before = packet(e, "n")
    d = read(e, "n")
    acts = edit_acts(tmp_path, d, ME, criteria=[{**untouched(d["criteria"][0]), "description": "it holds, measured"}])
    assert [t for t, _ in acts] == ["revise"]
    assert not any(map(refused, send(e, "n", acts)))
    after = packet(e, "n")
    assert [c.description for c in after.criteria] == ["it holds, measured"]
    return before, after


def test_an_edit_of_the_criteria_rewrites_nothing_else_of_the_packet(tmp_path):
    before, after = edit_the_criterion(tmp_path, {"description": "goal", "criteria": [criterion("c", "it holds")],
                                                  "accepted_risks": REGISTER[:1], "scope": ["no gui"]})
    assert after.accepted_risks == before.accepted_risks and after.scope == before.scope
    assert after.criteria[0].check == before.criteria[0].check


def test_an_edit_of_the_criteria_keeps_the_packets_own_components(tmp_path):
    before, after = edit_the_criterion(tmp_path, {"description": "goal", "criteria": [criterion("c", "it holds")],
                                                  "accepted_risks": REGISTER[:1], "risk_components": ["comp-A"]})
    assert after.risk_components == before.risk_components == ("comp-A",)


def test_an_edit_of_a_split_nodes_criteria_leaves_the_splits_components_out_of_its_packet(tmp_path):
    e = a_part(_engine(), {"description": "goal", "criteria": [criterion("c", "it holds")]})
    T.signal(e, "n", "ACCEPT", "exec-1")
    reg = [{**REGISTER[0], "component": "comp-X", "predictability": "STATISTICAL"}] + REGISTER[1:]
    r = T.TOOLS["decompose"](e, "n", [{"task_id": "m", "covers": ["c"], "assignee": "exec-2",
                                       "spec": {"description": "m", "criteria": [criterion("mc", "m")]}}],
                             accepted_risks=reg, risk_components=["comp-X"], agent="exec-1")
    e.wait_idle()
    assert not refused(r), r
    before = packet(e, "n").risk_components
    d = read(e, "n")
    assert d["risk_components"] == ["comp-X"]                  # …the split's, served where the form reads
    acts = edit_acts(tmp_path, d, ME, criteria=[{**untouched(d["criteria"][0]), "description": "it holds, measured"}])
    assert [t for t, _ in acts] == ["revise"]
    assert not any(map(refused, send(e, "n", acts)))
    assert packet(e, "n").risk_components == before == ()


# ── critic, 12-01: the issuer's last pre-filled risk removed ──

def test_the_issuer_removes_the_last_prefilled_risk(tmp_path):
    e = a_part(_engine(), {"description": "goal", "criteria": [criterion("c", "it holds")],
                           "accepted_risks": REGISTER[:1]})
    acts = edit_acts(tmp_path, read(e, "n"), ME, riskItems=[])
    assert acts[0] == ["edit_accepted_risks", {"accepted_risks": [], "register": "packet"}]
    out = send(e, "n", acts)
    assert not any(map(refused, out)), out
    assert packet(e, "n").accepted_risks == ()


def revisions(e, t):
    return sum(a.signal.name == "ASSIGN" and not a.rejected for a in e.audit_log(TaskId(t)))


def test_the_issuers_risks_only_edit_is_one_revision(tmp_path):
    e = a_part(_engine(), {"description": "goal", "criteria": [criterion("c", "it holds")],
                           "accepted_risks": REGISTER[:1]})
    was = revisions(e, "n")
    acts = edit_acts(tmp_path, read(e, "n"), ME, riskItems=[])
    send(e, "n", acts)
    assert [t for t, _ in acts] == ["edit_accepted_risks"] and revisions(e, "n") == was + 1


# ── W5: the dispute's positive closure carries the corrected contract ──

def challenged(e, packet_spec):
    a_part(e, packet_spec)
    T.signal(e, "n", "ACCEPT", "exec-1")
    T.signal(e, "n", "CHALLENGE", "exec-1", reason="criterion c is not decidable as written")
    e.wait_idle()
    assert e.graph.get_task(TaskId("n")).state.name == "CHALLENGED"
    return e


def answer_acts(tmp_path, d, risks_as, riskItems=None, **typed):
    e = edit_opened(tmp_path, d, risks_as, answer=True)
    form = {"criteria": [untouched(c) for c in d.get("criteria") or []], "risks": typed_risks(e, riskItems),
            "assignee": e["assignee"], "maxIt": "", "deadline": "", **typed}
    return call(tmp_path, "author.js", "answerActs", e, form)


def test_an_accepted_challenge_installs_the_corrected_criteria_in_the_same_act(tmp_path):
    e = challenged(_engine(), {"description": "goal", "criteria": [criterion("c", "it holds")],
                               "accepted_risks": REGISTER[:1], "scope": ["no gui"]})
    d, was, before = read(e, "n"), revisions(e, "n"), packet(e, "n")
    fixed = {**untouched(d["criteria"][0]), "description": "it holds, measured by the probe"}
    acts = answer_acts(tmp_path, d, ME, criteria=[fixed])
    assert [(t, b["signal"]) for t, b in acts] == [("signal", "ACCEPT_CHALLENGE")] and "new_spec" in acts[0][1]
    assert not any(map(refused, send(e, "n", acts)))
    t = e.graph.get_task(TaskId("n"))
    assert t.state.name == "OFFERED" and t.spec.criteria[0].description == "it holds, measured by the probe"
    assert [a.signal.name for a in e.audit_log(TaskId("n")) if not a.rejected][-1] == "ACCEPT_CHALLENGE"
    assert revisions(e, "n") == was                         # …no re-ASSIGN beside it: the dispute answered, not replaced
    assert t.spec.scope == before.scope and t.spec.accepted_risks == before.accepted_risks   # …the rest kept whole
    assert t.spec.criteria[0].check == before.criteria[0].check


def test_an_accepted_challenge_moves_the_deadline_attempts_and_executor_in_the_one_signal(tmp_path):
    e = challenged(_engine(), {"description": "goal", "criteria": [criterion("c", "it holds")]})
    acts = answer_acts(tmp_path, read(e, "n"), ME, maxIt="5", deadline="2031-03-04T05:06", assignee="exec-2")
    assert [t for t, _ in acts] == ["signal"] and "new_spec" not in acts[0][1], acts
    was = revisions(e, "n")
    assert not any(map(refused, send(e, "n", acts)))
    t = e.graph.get_task(TaskId("n"))
    assert (t.state.name, t.max_iterations, str(t.assignee)) == ("OFFERED", 5, "exec-2") and revisions(e, "n") == was
    assert local_of(read(e, "n")["deadline"]) == "2031-03-04T05:06"
    # …untouched, the form sends none of them
    acts = answer_acts(tmp_path, d := read(e, "n"), ME, maxIt="5", deadline=local_of(d["deadline"]))
    assert acts == [["signal", {"signal": "ACCEPT_CHALLENGE"}]]


def test_an_accepted_challenge_with_nothing_corrected_sends_no_new_spec(tmp_path):
    e = challenged(_engine(), {"description": "goal", "criteria": [criterion("c", "it holds")]})
    acts = answer_acts(tmp_path, read(e, "n"), ME)
    assert acts == [["signal", {"signal": "ACCEPT_CHALLENGE"}]]
    assert not any(map(refused, send(e, "n", acts))) and e.graph.get_task(TaskId("n")).state.name == "OFFERED"


def test_an_accepted_challenge_removing_the_last_prefilled_risk_rides_the_answer(tmp_path):
    e = challenged(_engine(), {"description": "goal", "criteria": [criterion("c", "it holds")],
                               "accepted_risks": REGISTER[:1]})
    acts = answer_acts(tmp_path, read(e, "n"), ME, riskItems=[])
    assert [t for t, _ in acts] == ["signal"] and acts[0][1]["new_spec"]["accepted_risks"] == []
    assert not any(map(refused, send(e, "n", acts)))
    assert packet(e, "n").accepted_risks == () and e.graph.get_task(TaskId("n")).state.name == "OFFERED"


# ── critic, 12-01 (round 2) ──

NO_EXPECT = {"behaviour": "", "command": "test -f out.txt", "expect": ""}


def test_an_edit_of_one_criterion_keeps_a_neighbours_check_the_engine_pins(tmp_path):
    e = a_part(_engine(), {"description": "goal", "criteria": [criterion("c", "it holds"),
                                                               {"name": "z", "description": "out exists", "check": [NO_EXPECT]}]})
    d = read(e, "n")
    crits = [{**untouched(d["criteria"][0]), "description": "it holds, measured"}, untouched(d["criteria"][1])]
    acts = edit_acts(tmp_path, d, ME, criteria=crits)
    assert not any(map(refused, send(e, "n", acts))), acts
    z = next(c for c in packet(e, "n").criteria if c.name == "z")
    assert [p.command for p in z.check] == ["test -f out.txt"]


def test_an_accepted_challenge_keeps_a_neighbours_check_the_engine_pins(tmp_path):
    e = challenged(_engine(), {"description": "goal", "criteria": [criterion("c", "it holds"),
                                                                   {"name": "z", "description": "out exists", "check": [NO_EXPECT]}]})
    d = read(e, "n")
    acts = answer_acts(tmp_path, d, ME, criteria=[{**untouched(d["criteria"][0]), "description": "fixed"},
                                                  untouched(d["criteria"][1])])
    assert not any(map(refused, send(e, "n", acts))), acts
    assert e.graph.get_task(TaskId("n")).state.name == "OFFERED"
    assert [p.command for p in next(c for c in packet(e, "n").criteria if c.name == "z").check] == ["test -f out.txt"]


def test_the_issuers_risks_and_bound_changed_together_are_one_revision(tmp_path):
    e = a_part(_engine(), {"description": "goal", "criteria": [criterion("c", "it holds")],
                           "accepted_risks": REGISTER[:1]}, max_iterations=3)
    was = revisions(e, "n")
    acts = edit_acts(tmp_path, read(e, "n"), ME, riskItems=[REGISTER[0]["item"], "the network may be down"], maxIt="6")
    assert [t for t, _ in acts] == ["revise"]
    assert not any(map(refused, send(e, "n", acts)))
    t = e.graph.get_task(TaskId("n"))
    assert revisions(e, "n") == was + 1 and t.max_iterations == 6 and len(t.spec.accepted_risks) == 2


def test_a_cancelled_parts_criterion_can_be_put_on_a_new_part(tmp_path):
    e = a_split(_engine())
    T.signal(e, "k1", "CANCEL", ME, reason="not needed this way")
    T.signal(e, "k1", "CONFIRM_CANCEL", "exec-1", in_flight="nothing")
    e.wait_idle()
    assert e.graph.get_task(TaskId("k1")).state.name == "ABANDONED"
    d = read(e, "r")
    dec = dec_opened(tmp_path, d)
    assert "k1" not in [k["id"] for k in dec["standing"]] and picks_opened(dec)["a"] == ""   # …offered as unmapped
    out = decompose_out(tmp_path, d, [{**FORM, "desc": "again", "assignee": "exec-1",
                                       "criteria": [criterion("k3c", "k3")]}], a="0")
    assert "unmap" not in out["body"]
    admitted(e, out["body"])
    kid = out["body"]["children"][0]["task_id"]
    assert mapped(e, "r") == [("a", kid), ("b", "k2")]


def test_an_accepted_challenge_keeps_the_packets_own_components(tmp_path):
    e = challenged(_engine(), {"description": "goal", "criteria": [criterion("c", "it holds")],
                               "risk_components": ["comp-A"]})
    d = read(e, "n")
    acts = answer_acts(tmp_path, d, ME, criteria=[{**untouched(d["criteria"][0]), "description": "fixed"}])
    send(e, "n", acts)
    assert packet(e, "n").risk_components == ("comp-A",)


def test_the_panel_routes_each_dispute_and_block_answer_to_its_form():
    acts = (HERE.parent / "gfso" / "web" / "js" / "acts.js").read_text(encoding="utf-8")
    assert "if (a.sig === 'ACCEPT_CHALLENGE') return openEdit({id: a.id, regs: a.regs, answer: 1});" in acts
    assert "if (a.sig === 'RESOLVE_BLOCK') return resolveForm(a);" in acts and "if (a.sig === 'BLOCK') return blockForm(a);" in acts
    assert "if (a.sig === 'DELIVER') return deliverForm(a);" in acts
    # …and Edit's «changed» is against what the drawn rows read back, the stand-in above (`asRead`) only modelling it
    author = (HERE.parent / "gfso" / "web" / "js" / "author.js").read_text(encoding="utf-8")
    assert "(d.criteria || []).forEach(addEditCriterion);" in author and "edit.crits = readCrits($('edit-criteria-rows'));" in author


def test_a_criterion_with_a_line_break_is_rewritten_by_no_edit_that_left_it_alone(tmp_path):
    e = a_part(_engine(), {"description": "goal", "criteria": [
        {"name": "c", "description": "it holds\non two lines",
         "check": [{"behaviour": "reads", "command": "", "expect": "", "procedure": "open the file\nit says ok"}]}]},
        max_iterations=3)
    d, before = read(e, "n"), packet(e, "n")
    assert edit_acts(tmp_path, d, ME) == []
    assert edit_acts(tmp_path, d, ME, assignee="exec-2") == [["reassign", {"assignee": "exec-2"}]]
    acts = edit_acts(tmp_path, d, ME, maxIt="9")
    assert acts == [["revise", {"max_iterations": 9}]]
    assert not any(map(refused, send(e, "n", acts))) and packet(e, "n") == before


def test_the_issuer_changes_a_criterion_and_removes_the_last_prefilled_risk_in_one_edit(tmp_path):
    e = a_part(_engine(), {"description": "goal", "criteria": [criterion("c", "it holds")],
                           "accepted_risks": REGISTER[:1]})
    d = read(e, "n")
    acts = edit_acts(tmp_path, d, ME, riskItems=[], criteria=[{**untouched(d["criteria"][0]), "description": "measured"}])
    assert [t for t, _ in acts] == ["edit_accepted_risks", "revise"]
    assert not any(map(refused, send(e, "n", acts))), acts
    assert packet(e, "n").accepted_risks == () and packet(e, "n").criteria[0].description == "measured"


def test_the_decomposers_own_register_is_no_revision(tmp_path):
    e = a_split(_engine())
    before = packet(e, "r")
    d = read(e, "r")
    item = d["accepted_risks_recorded"][-1]["item"]            # …its denial kept, the other entry taken out
    assert d["accepted_risks_recorded"][-1]["denial"]
    acts = edit_acts(tmp_path, d, ME, riskItems=[item])
    assert [t for t, _ in acts] == ["edit_accepted_risks"]
    assert not any(map(refused, send(e, "r", acts)))
    assert [n["item"] for n in register_items(e, "r")] == [item] and packet(e, "r") == before


# ── W2, W3: Decompose re-admits without rewriting what stands ──

def test_a_done_childs_criterion_stays_on_it_and_the_register_is_not_rewritten(tmp_path):
    e = a_split(_engine())
    done(e, "k1")
    with_criterion_c(e)
    register = register_items(e, "r")
    out = decompose_out(tmp_path, read(e, "r"), [{**FORM, "desc": "part c", "assignee": "exec-1",
                                                  "criteria": [criterion("k3c", "k3")]}], c="0")
    assert "accepted_risks" not in out["body"] and "unmap" not in out["body"] and "consumes" not in out
    admitted(e, out["body"])
    new = out["body"]["children"][0]["task_id"]
    assert mapped(e, "r") == sorted([("a", "k1"), ("b", "k2"), ("c", new)])
    assert e.graph.get_task(TaskId("k1")).state.name == "DONE"
    assert register_items(e, "r") == register


def test_a_changed_denial_keeps_the_splits_components(tmp_path):
    e = a_split(_engine(), components=["comp-X"])
    before = register_of(e.graph.get_task(TaskId("r")))
    assert before.components == ("comp-X",)
    out = decompose_out(tmp_path, read(e, "r"), [FORM], denial={"p": "0.3", "why": "worse than thought"})
    admitted(e, out["body"])
    after = register_of(e.graph.get_task(TaskId("r")))
    assert after.components == ("comp-X",)
    assert [n.to_dict() for n in after.items if not n.denial] == [n.to_dict() for n in before.items if not n.denial]
    assert [(n.p, n.justification) for n in after.items if n.denial] == [(0.3, "worse than thought")]
    # …and the denial as it opened is nothing to send
    assert decompose_out(tmp_path, read(e, "r"), [FORM])["error"].startswith("Nothing to change")


# ── W4: each criterion on the part chosen for it ──

def test_a_criterion_lands_on_the_part_chosen_for_it_and_a_half_filled_part_is_said(tmp_path):
    e = with_criterion_c(a_split(_engine()))
    d = read(e, "r")
    # …form 0 blank (the one the form opens with), form 1 the part chosen for «c»
    out = decompose_out(tmp_path, d, [FORM, {**FORM, "desc": "chosen", "assignee": "exec-2",
                                             "criteria": [criterion("k3c", "k3")]}], c="1")
    kids = out["body"]["children"]
    assert [k["spec"]["description"] for k in kids] == ["chosen"]
    admitted(e, out["body"])
    assert ("c", kids[0]["task_id"]) in mapped(e, "r")
    assert e.graph.get_task(TaskId(kids[0]["task_id"])).spec.description == "chosen"
    # …a part chosen and left without its executor is said, never dropped
    assert "part 1" in decompose_out(tmp_path, d, [{**FORM, "desc": "no executor"}], c="0")["error"]


# ── critic, 12-01: a criterion re-pointed MOVES ──

def test_a_criterion_repointed_from_one_standing_part_to_another_moves(tmp_path):
    e = a_split(_engine(), crits=("a", "b", "c"), kids=(("k1", ("a", "c")), ("k2", ("b",))))
    out = decompose_out(tmp_path, read(e, "r"), [FORM], a="s:k2")
    assert "consumes" not in out
    admitted(e, out["body"])
    assert mapped(e, "r") == [("a", "k2"), ("b", "k2"), ("c", "k1")]


def test_moving_a_co_covered_criterion_takes_off_only_the_pair_the_form_showed(tmp_path):
    e = a_split(_engine(), crits=("a", "b", "c"), kids=(("k1", ("a", "b")), ("k2", ("a", "c"))))
    d = read(e, "r")
    shown = dec_opened(tmp_path, d)["mapped"]["a"]
    hidden = "k1" if shown == "k2" else "k2"
    out = decompose_out(tmp_path, d, [{**FORM, "desc": "new a", "assignee": "exec-1",
                                       "criteria": [criterion("k3c", "k3")]}], a="0")
    assert out["body"]["unmap"] == [{"criterion_name": "a", "child_id": shown}]
    admitted(e, out["body"])
    assert ("a", hidden) in mapped(e, "r") and ("a", shown) not in mapped(e, "r")


def test_moving_a_done_parts_only_criterion_says_it_consumes_that_part(tmp_path):
    e = a_split(_engine())
    done(e, "k1")
    out = decompose_out(tmp_path, read(e, "r"), [FORM], a="s:k2")
    assert out["consumes"] == ["k1"]
    admitted(e, out["body"])
    assert mapped(e, "r") == [("a", "k2"), ("b", "k2")]


# ── W6: a BLOCK names what it waits on, its answer confirms or refutes ──

def blocked(tmp_path):
    """`k1` BLOCKed by its executor naming `K2` on the page; `k2` then DONE. → the engine and k1's waits as the
    RESOLVE_BLOCK form reads them."""
    e = a_split(_engine())
    T.signal(e, "k1", "ACCEPT", "exec-1")
    tasks = [T.task_out(t, e, plan=False) for t in e.all_tasks()]
    named = call(tmp_path, "acts.js", "nodesNamed", "K2", tasks)
    body = call(tmp_path, "acts.js", "blockBody", "waits on the parser", named)
    assert body == {"reason": "waits on the parser", "blocker_task_ids": ["k2"]}
    assert T.signal(e, "k1", "BLOCK", "exec-1", **body).get("accepted")
    e.wait_idle()
    [edge] = dep_records(e, "k2", "k1")
    assert edge.discovered and edge.provisional
    done(e, "k2")
    assert e.graph.get_task(TaskId("k1")).state.name == "BLOCKED"
    return e, read(e, "k1")["blocked_by"]["waits_on"]


@pytest.mark.parametrize("ticked, none, real", [([True], False, True), ([False], False, False), ([True], True, False)],
                         ids=["confirmed", "nothing-ticked", "none-ticked"])
def test_a_resolve_block_confirms_what_was_ticked_and_refutes_the_rest(tmp_path, ticked, none, real):
    e, waits = blocked(tmp_path)
    assert waits == ["k2"]
    body = call(tmp_path, "acts.js", "resolveBody", "the parser landed", waits, ticked, none)
    assert T.signal(e, "k1", "RESOLVE_BLOCK", ME, **body).get("accepted"), body
    e.wait_idle()
    [edge] = dep_records(e, "k2", "k1")
    assert not edge.provisional
    assert edge.refuted is (not real)


# ── W7: a delivery carries its self-check and its build ──

def test_a_delivery_carries_its_self_check_and_build(tmp_path):
    # …an internal part (its executor the split's, §10.3): the one where the self-check is the record it is validated on
    e = a_split(_engine(), executors=(ME,))
    T.signal(e, "k1", "ACCEPT", ME)
    body = call(tmp_path, "acts.js", "deliverBody", "ran the k1 check: k1 holds", "PASS", "make")
    assert T.signal(e, "k1", "DELIVER", ME, **body).get("accepted")
    e.wait_idle()
    [entry] = [a for a in e.audit_log(TaskId("k1")) if a.signal.name == "DELIVER" and not a.rejected]
    assert entry.build == "make" and entry.result == "ran the k1 check: k1 holds"
    v = T.get_verdict(e, "k1")
    assert v["verdict"] == "PASS" and f"SELF-REPORTED by {ME}" in json.dumps(v)
    assert call(tmp_path, "acts.js", "deliverBody", "done", "", "") == {"result": "done"}


# ── W8, W9, W10, W11, W13, W14, W15: what the page offers and says, read as text ──

def test_the_pages_words_and_catch_alls_say_what_the_canon_does():
    js = lambda f: (HERE.parent / "gfso" / "web" / "js" / f).read_text(encoding="utf-8")
    panel, hints, header, projects = js("panel.js"), js("hints.js"), js("header.js"), js("projects.js")
    # W8 — with no step named under a mode, the issuer's catch-alls the engine names this page's are still offered
    assert "if (!steps.length) { const btns = signed([...open, ...moves]);" in panel
    # W9 — on a graph people hold no deadline is suspended: said by the engine's word of the project's time, guessed nowhere
    # (what each state says: test_a_project_held_until_start_reads_as_waiting)
    assert "Deadlines run on as always" in hints and "time_held" in header and "no timeout fires" not in hints
    # W10 — ESCALATED blames no party; W11 — the L2 way out is the split's, never lowering the parent's criteria
    assert "The executor stopped" not in hints and "A wait ran out or the rework budget was spent" in hints
    assert "EDIT the criteria this names" not in hints and "DECOMPOSE again" in hints
    # W13 — work past the system is no protocol defect; W14 — no live key row for a FAIL closure; W15 — ESCALATED not «failed»
    assert "a decision with no record is a defect" not in hints
    assert "head: 'Closed by FAIL'" not in hints
    assert "'escalated, the issuer decides'" in projects and "r.done_reason === 'FAIL' ? 'failed'" not in projects
