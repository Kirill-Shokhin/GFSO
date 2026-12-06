"""next_step — the execution forcing-point. Driven deterministically (no LLM): a scripted 'agent' does
exactly what each directive says via real signals, and the graph must reach COMPLETE with children fully
done before the parent aggregates. Proves the linearization + the completion gate — not a mock."""
from gfso.engine import Engine
from gfso.adapters.llm.stub import StubLLM
import json

from gfso.core.types import (TaskId, AgentId, Spec, Criteria, CriterionMapping, DepEdge, Signal,
                             SignalData, Action, EXECUTOR_ACTIONS, SPAWNABLE_ACTIONS)
from tests.support import REGISTER_SPLIT, criterion, make_engine, pinned, REGISTER, first_step, head_step
from gfso import config, signin, tools as T
from gfso.core.types import Mode
from tests.test_the_mode_decides_who_holds_what import _RISK, _engine


def _sp(d, *c):
    return Spec(d, tuple(Criteria(n, t, check=pinned(n)) for n, t in c))


def _drive(e: Engine, root: TaskId, agent: AgentId, max_steps: int = 50):
    """Loop next_step; perform each directive via real signals (execute/deliver = self-report). Returns the
    ordered list of (action, task_id) taken."""
    order = []
    for _ in range(max_steps):
        s = head_step(e, root)
        if s.get("complete"):
            return order
        assert not s.get("stuck"), s
        tid = TaskId(s["task_id"])
        order.append((s["action"], s["task_id"]))
        if s["action"] == "accept":
            e.send_signal_sync(SignalData(signal=Signal.ACCEPT, task_id=tid, source=agent))
        elif s["action"] in ("execute", "deliver", "rework"):
            e.send_signal_sync(SignalData(signal=Signal.DELIVER, task_id=tid, source=agent, result="ok"))
        elif s["action"] == "validate":
            e.send_signal_sync(SignalData(signal=Signal.PASS, task_id=tid, source=agent))
        e.wait_idle()
    raise AssertionError(f"did not complete in {max_steps} steps; order={order}")


def test_next_step_drives_to_completion_children_before_parent():
    A = AgentId("exec")
    e = make_engine(llm=StubLLM(), validate_signals=False)
    e.start()
    # root accepted + decomposed into two leaf children
    e.assign_task(TaskId("root"), _sp("root", ("ra", "a"), ("rb", "b")), A); e.wait_idle()
    e.send_signal_sync(SignalData(signal=Signal.ACCEPT, task_id=TaskId("root"), source=A)); e.wait_idle()
    e.decompose_task(TaskId("root"),
                     [(TaskId("a"), _sp("a", ("x", "x")), A), (TaskId("b"), _sp("b", ("y", "y")), A)],
                     [CriterionMapping("ra", TaskId("a")), CriterionMapping("rb", TaskId("b"))], register=REGISTER_SPLIT); e.wait_idle()

    order = _drive(e, TaskId("root"), A)

    assert head_step(e, TaskId("root"))["complete"]                    # reached COMPLETE
    assert e.graph.get_state(TaskId("root")).name == "DONE"
    # children fully done BEFORE the parent aggregates (deliver)
    root_deliver = next(i for i, (a, t) in enumerate(order) if t == "root" and a == "deliver")
    last_a = max(i for i, (a, t) in enumerate(order) if t == "a")
    last_b = max(i for i, (a, t) in enumerate(order) if t == "b")
    assert last_a < root_deliver and last_b < root_deliver
    # every child reached validate before that
    assert ("validate", "a") in order and ("validate", "b") in order


def test_next_step_gate_blocks_early_completion():
    """While any node is unfinished, next_step never reports complete (the agent cannot stop early)."""
    A = AgentId("exec")
    e = make_engine(llm=StubLLM(), validate_signals=False)
    e.start()
    e.assign_task(TaskId("root"), _sp("root", ("ra", "a")), A); e.wait_idle()
    e.send_signal_sync(SignalData(signal=Signal.ACCEPT, task_id=TaskId("root"), source=A)); e.wait_idle()
    e.decompose_task(TaskId("root"), [(TaskId("a"), _sp("a", ("x", "x")), A)],
                     [CriterionMapping("ra", TaskId("a"))], register=REGISTER_SPLIT); e.wait_idle()
    # child still in OFFERED → not complete, directive points at the child
    s = head_step(e, TaskId("root"))
    assert not s.get("complete")
    assert s["task_id"] == "a" and s["action"] == "accept"


def test_next_step_respects_dependency_order():
    """A consumer leaf is not offered for EXECUTE until its producer has PASSED — next_step linearizes by the
    Dep edges, not just by tree position (BUG-5)."""
    A = AgentId("exec")
    e = make_engine(llm=StubLLM(), validate_signals=False)
    e.start()
    e.assign_task(TaskId("root"), _sp("root", ("ra", "a"), ("rb", "b")), A); e.wait_idle()
    e.send_signal_sync(SignalData(signal=Signal.ACCEPT, task_id=TaskId("root"), source=A)); e.wait_idle()
    b_spec = Spec("b", (Criteria("y", "y", check=pinned("y")),))
    e.decompose_task(TaskId("root"),
                     [(TaskId("a"), _sp("a", ("x", "x")), A), (TaskId("b"), b_spec, A)],
                     [CriterionMapping("ra", TaskId("a")), CriterionMapping("rb", TaskId("b"))], register=REGISTER_SPLIT,
                     deps={"b": (DepEdge(TaskId("a"), TaskId("b"), glue="needs a's output"),)}); e.wait_idle()
    for cid in ("a", "b"):  # both EXECUTING leaves now
        e.send_signal_sync(SignalData(signal=Signal.ACCEPT, task_id=TaskId(cid), source=A)); e.wait_idle()

    assert head_step(e, TaskId("root"))["task_id"] == "a"              # producer first — b is dep-gated
    e.send_signal_sync(SignalData(signal=Signal.DELIVER, task_id=TaskId("a"), source=A, result="ok")); e.wait_idle()
    e.send_signal_sync(SignalData(signal=Signal.PASS, task_id=TaskId("a"), source=A)); e.wait_idle()
    assert head_step(e, TaskId("root"))["task_id"] == "b"              # a PASSED → consumer b unblocked


def test_next_step_re_accepts_reauthored_parent_first():
    """A re-authored parent drops back to OFFERED with its subtree retained → next_step RE-ACCEPTs it before
    driving the children (obs: else the graph finished all children while the root still showed 'accept')."""
    A = AgentId("exec")
    e = make_engine(llm=StubLLM(), validate_signals=False)
    e.start()
    e.assign_task(TaskId("root"), _sp("root", ("ra", "a")), A); e.wait_idle()
    e.send_signal_sync(SignalData(signal=Signal.ACCEPT, task_id=TaskId("root"), source=A)); e.wait_idle()
    e.decompose_task(TaskId("root"), [(TaskId("a"), _sp("a", ("x", "x")), A)],
                     [CriterionMapping("ra", TaskId("a"))], register=REGISTER_SPLIT); e.wait_idle()
    e.send_signal_sync(SignalData(signal=Signal.ACCEPT, task_id=TaskId("a"), source=A)); e.wait_idle()  # a EXECUTING
    e.edit_accepted_risks(TaskId("root"), (), A); e.wait_idle()               # re-author → root back to OFFERED, child kept
    s = head_step(e, TaskId("root"))
    assert s["task_id"] == "root" and s["action"] == "accept"       # re-accept parent BEFORE its child executes


def test_a_standing_offer_never_outranks_the_work_in_hand():
    """A person-held graph: a direction re-offered with nothing under way beneath it is a standing offer (its owner may
    abstain, §12.9) — the step is the work already consented, not "RE-ACCEPT" of the offer (gfso-dev-draft
    2026-11-18: the step said re-accept the first offered direction while the stream's taken node went unnamed)."""
    A = AgentId("exec")
    e = make_engine(llm=StubLLM(), validate_signals=False)
    e.start()
    e.assign_task(TaskId("root"), _sp("root", ("ra", "a"), ("rp", "p")), A); e.wait_idle()
    e.send_signal_sync(SignalData(signal=Signal.ACCEPT, task_id=TaskId("root"), source=A)); e.wait_idle()
    e.decompose_task(TaskId("root"), [(TaskId("a"), _sp("a", ("x", "x")), A), (TaskId("p"), _sp("p", ("y", "y")), A)],
                     [CriterionMapping("ra", TaskId("a")), CriterionMapping("rp", TaskId("p"))],
                     register=REGISTER_SPLIT); e.wait_idle()
    e.send_signal_sync(SignalData(signal=Signal.ACCEPT, task_id=TaskId("p"), source=A)); e.wait_idle()
    e.decompose_task(TaskId("p"), [(TaskId("q"), _sp("q", ("z", "z")), A)],
                     [CriterionMapping("y", TaskId("q"))], register=REGISTER_SPLIT); e.wait_idle()
    e.edit_accepted_risks(TaskId("p"), (), A); e.wait_idle()           # p re-offered, nothing under way beneath it
    e.send_signal_sync(SignalData(signal=Signal.ACCEPT, task_id=TaskId("a"), source=A)); e.wait_idle()  # a in hand
    assert e.graph.get_task(TaskId("p")).state.name == "OFFERED"
    s = head_step(e, TaskId("root"))
    assert (s["task_id"], s["action"]) == ("a", "execute"), s
    p = next(x for x in e.next_steps(TaskId("root"))["steps"] if x["task_id"] == "p")
    assert p["action"] == "accept" and "split stands" in p["directive"] and "RE-ACCEPT" not in p["directive"]


def test_next_step_no_graph_and_complete():
    e = make_engine(llm=StubLLM(), validate_signals=False)
    e.start()
    assert head_step(e)["complete"] is False                         # empty → not complete, asks to build
    A = AgentId("exec")
    e.assign_task(TaskId("solo"), _sp("solo", ("c", "c")), A); e.wait_idle()
    _drive(e, TaskId("solo"), A)                                       # a single leaf node drives to done
    assert head_step(e, TaskId("solo"))["complete"]


def test_next_steps_parallel_frontier():
    """v2: next_steps returns the FULL frontier; independent execute-leaves are marked parallel_ok, a
    dep-gated consumer is NOT offered, and the frontier shrinks/unblocks as producers PASS."""
    A = AgentId("exec")
    e = make_engine(llm=StubLLM(), validate_signals=False)
    e.start()
    e.assign_task(TaskId("root"), _sp("root", ("ra", "a"), ("rb", "b"), ("rc", "c")), A); e.wait_idle()
    e.send_signal_sync(SignalData(signal=Signal.ACCEPT, task_id=TaskId("root"), source=A)); e.wait_idle()
    # a and b are independent leaves; c consumes a's output (dep-gated until a PASSES)
    c_spec = Spec("c", (Criteria("z", "z", check=pinned("z")),))
    e.decompose_task(TaskId("root"),
                     [(TaskId("a"), _sp("a", ("x", "x")), A), (TaskId("b"), _sp("b", ("y", "y")), A),
                      (TaskId("c"), c_spec, A)],
                     [CriterionMapping("ra", TaskId("a")), CriterionMapping("rb", TaskId("b")),
                      CriterionMapping("rc", TaskId("c"))], register=REGISTER_SPLIT,
                     deps={"c": (DepEdge(TaskId("a"), TaskId("c"), glue="needs a"),)}); e.wait_idle()
    for cid in ("a", "b", "c"):
        e.send_signal_sync(SignalData(signal=Signal.ACCEPT, task_id=TaskId(cid), source=A)); e.wait_idle()

    fr = e.next_steps(TaskId("root"))
    assert not fr["complete"]
    by_id = {s["task_id"]: s for s in fr["steps"]}
    # a and b: independent execute-leaves, offered together, parallel-safe
    assert by_id["a"]["action"] == "execute" and by_id["a"]["parallel_ok"]
    assert by_id["b"]["action"] == "execute" and by_id["b"]["parallel_ok"]
    assert "c" not in by_id                                   # dep-gated: producer a has not PASSED

    # finish a → c joins the frontier; b still there
    e.send_signal_sync(SignalData(signal=Signal.DELIVER, task_id=TaskId("a"), source=A, result="ok")); e.wait_idle()
    e.send_signal_sync(SignalData(signal=Signal.PASS, task_id=TaskId("a"), source=A)); e.wait_idle()
    by_id = {s["task_id"]: s for s in e.next_steps(TaskId("root"))["steps"]}
    assert by_id["c"]["action"] == "execute" and by_id["c"]["parallel_ok"]
    assert by_id["b"]["action"] == "execute"


def test_next_steps_orders_issuer_actions_before_executes():
    """Non-execute steps (validate) come ahead of execute-leaves in the frontier ordering (priority)."""
    A = AgentId("exec")
    e = make_engine(llm=StubLLM(), validate_signals=False)
    e.start()
    e.assign_task(TaskId("root"), _sp("root", ("ra", "a"), ("rb", "b")), A); e.wait_idle()
    e.send_signal_sync(SignalData(signal=Signal.ACCEPT, task_id=TaskId("root"), source=A)); e.wait_idle()
    e.decompose_task(TaskId("root"),
                     [(TaskId("a"), _sp("a", ("x", "x")), A), (TaskId("b"), _sp("b", ("y", "y")), A)],
                     [CriterionMapping("ra", TaskId("a")), CriterionMapping("rb", TaskId("b"))], register=REGISTER_SPLIT); e.wait_idle()
    for cid in ("a", "b"):
        e.send_signal_sync(SignalData(signal=Signal.ACCEPT, task_id=TaskId(cid), source=A)); e.wait_idle()
    # a delivers → VALIDATING; frontier = validate(a) BEFORE execute(b)
    e.send_signal_sync(SignalData(signal=Signal.DELIVER, task_id=TaskId("a"), source=A, result="ok")); e.wait_idle()
    steps = e.next_steps(TaskId("root"))["steps"]
    actions = [(s["action"], s["task_id"]) for s in steps]
    assert actions.index(("validate", "a")) < actions.index(("execute", "b"))
    assert not steps[0]["parallel_ok"]                       # validate is issuer-side, not a parallel leaf


def test_frontier_is_del_aware(monkeypatch):
    """Del is REAL on the frontier: signed by a token for my name, my nodes carry mine=true; a node assigned to
    someone else is VISIBLE but its executor-step directive is hands-off — and the FSM would reject my
    executor signal on it anyway (source ≠ Del)."""
    e = make_engine(llm=StubLLM(), validate_signals=True)
    e.start()
    # `mine1` is the project's one root, the person's goal set for claude-main (a goal he accepts is started by
    # his login alone); his node hangs under it as a child with its coverage declared, so what holds `his1` back
    # on the frontier is Del and nothing else.
    T.create_task(e, "mine1", {"description": "agent node", "criteria": [criterion("a", "A")]},
                  assignee="claude-main")                             # Del=claude-main
    signed = config.CALLER.set(signin.by_token(signin.issue("claude-main")[1]))
    try:
        T.decompose(e, "mine1", [{"task_id": "his1", "spec": {"description": "human node",
                                                             "criteria": [criterion("b", "B")]},
                                  "assignee": "kirill", "covers": ["a"]}], accepted_risks=REGISTER)
        steps = T.next_steps(e)["steps"]
    finally:
        config.CALLER.reset(signed)
    by_id = {s["task_id"]: s for s in steps}
    assert by_id["mine1"]["mine"] is True and by_id["mine1"]["assignee"] == "claude-main"
    assert by_id["his1"]["mine"] is False and "NOT YOURS" in by_id["his1"]["directive"]
    # the FSM enforces it, not just the directive: my ACCEPT on his node is REJECTED
    r = T.signal(e, "his1", "ACCEPT", "claude-main")
    assert r["accepted"] is False and "not executor" in r["error"]
    # and the rightful executor passes
    assert T.signal(e, "his1", "ACCEPT", "kirill")["state"] == "EXECUTING"
    e.stop()


def test_a_refused_signal_says_which_kind_of_refusal_it_was():
    """A rejection an operator can act on — the two refusals are not the same problem.

    A signal the STATE does not admit is a wrong move; a signal the state admits whose transition
    GUARD refused it is a right move on a node that is not ready. Both used to print the same
    sentence, built from the state's own action list — so the first thing a new operator saw was
    "ASSIGN is not valid in state OFFERED — valid here: [… 'ASSIGN']", which contradicts itself.
    """
    e = make_engine(llm=StubLLM(), validate_signals=True)
    e.start()
    T.create_task(e, "n", {"description": "node", "criteria": [criterion("c", "C")]},
                  assignee="human")

    guard = T.signal(e, "n", "ASSIGN", "user")           # its issuer, the person: state-valid, guard says no
    assert guard["accepted"] is False
    assert "ASSIGN" in [s.name for s in e.available_actions(TaskId("n"))]
    assert "GUARD" in guard["error"] and "not admitted by state" not in guard["error"]

    wrong = T.signal(e, "n", "DELIVER", "human")         # OFFERED admits no DELIVER at all
    assert wrong["accepted"] is False
    assert "not admitted by state OFFERED" in wrong["error"] and "ACCEPT" in wrong["error"]
    e.stop()


def test_the_frontier_speaks_the_action_vocabulary_and_the_wire_form_is_unchanged():
    """Nine words, three lists that had to agree about them, and no owner.

    The frontier authored the action names as bare strings, the dispatcher compared against four of
    them, and a third list in the tool surface named five — three copies of one vocabulary, each
    free to drift. They now come from `Action` in `core.types.enums`, with the two subsets named
    beside it rather than re-spelled at each site.

    The wire form is what makes this safe to do at all: a `StrEnum` serialises to exactly the same
    bytes, and the measurement arm dispatches on these exact strings — a new spelling would end its
    runs silently rather than loudly."""
    assert Action.ACCEPT == "accept"                             # equal to the string it replaced
    assert json.dumps({"action": Action.ACCEPT}) == json.dumps({"action": "accept"})  # on the wire
    assert f"{Action.VALIDATE}" == "validate"                    # …and in any directive text
    assert SPAWNABLE_ACTIONS <= EXECUTOR_ACTIONS                 # the dispatcher's set is a subset
    assert Action.CONFIRM_CANCEL in EXECUTOR_ACTIONS and Action.CONFIRM_CANCEL not in SPAWNABLE_ACTIONS
    assert {str(a) for a in Action} == {"accept", "execute", "deliver", "rework", "revise",
                                        "validate", "review", "resolve", "confirm_cancel"}


def test_a_step_names_who_would_sign_it():
    """A directive names the exact next command, and on a door that requires a signer it was
    incomplete: "signal ACCEPT to put it back to work" → `signal needs source` (CLI door,
    2026-09-02). The engine knows whose move it is (§11.2: a validate is the issuer's, work is the
    executor's), so the step says so and a door that takes the signer can copy it."""
    e = make_engine(check_interval=10_000)
    e.start()
    T.create_task(e, "root", {"description": "r", "criteria": [criterion("c", "C")]}, assignee="boss")
    T.decompose(e, "root", [{"task_id": "kid", "spec": {"description": "k", "criteria": [criterion("k1", "K")]},
                             "assignee": "worker", "covers": ["c"]}], accepted_risks=REGISTER)

    step = next(s for s in T.next_steps(e)["steps"] if s["task_id"] == "kid")
    assert step["signed_by"] == "worker", "taking and doing the work is the executor's signature"
    assert step["role"] == "executor"

    T.signal(e, "kid", "ACCEPT", "worker")
    T.signal(e, "kid", "DELIVER", "worker", result="did it")
    val = next(s for s in T.next_steps(e)["steps"] if s["task_id"] == "kid")
    assert val["action"] == "validate" and val["signed_by"] == "boss", "the verdict is the issuer's"
    assert val["role"] == "issuer"            # the role, not only the name: one party may hold both
    e.stop()


def test_a_split_owed_is_the_executors_step_in_every_field():
    """A leaf owing its split is its executor's act (§11.5); the step's `role` read it as the issuer's while its
    `performed_by` said the executor, and the page trusts `role` (critic over 70452b2)."""
    e = _engine(Mode.SEMI)
    T.TOOLS["create_task"](e, "root", {"description": "the goal", "accepted_risks": _RISK,
                                       "criteria": [criterion("g", "G holds")]})
    e.wait_idle()
    step = next(s for s in T.next_steps(e)["steps"] if s["task_id"] == "root")
    assert step["role"] == "executor" and step["signed_by"] == step["performed_by"] == str(step["assignee"]), step
    e.stop()


def test_a_step_asked_under_a_node_comes_from_beneath_it():
    """`root_id` scopes the walk to that node's subtree: on one graph carrying several streams, the holder of one asked
    for his next step and was handed another stream's verdict to sign, the work in his own hands unnamed (the dev graph,
    2026-11-20: asked under root.engineering, answered with a ui node, `mine: false`)."""
    e = make_engine(check_interval=10_000)
    e.start()
    T.create_task(e, "root", {"description": "r", "criteria": [criterion("c", "C"), criterion("d", "D")]},
                  assignee="boss")
    T.decompose(e, "root", [{"task_id": "a", "spec": {"description": "a", "criteria": [criterion("a1", "A")]},
                             "assignee": "ua", "covers": ["c"]},
                            {"task_id": "b", "spec": {"description": "b", "criteria": [criterion("b1", "B")]},
                             "assignee": "ub", "covers": ["d"]}], accepted_risks=REGISTER)
    for n, who in (("a", "ua"), ("b", "ub")):
        T.signal(e, n, "ACCEPT", who)
    T.signal(e, "a", "DELIVER", "ua", result="did it")
    e.wait_idle()
    assert first_step(e)["task_id"] != "b", "control: unscoped, a step outside b comes first"
    s = first_step(e, "b")
    assert s["task_id"] == "b" and s["action"] == "execute", s
    assert {x["task_id"] for x in T.next_steps(e, "b")["steps"]} == {"b"}
    e.stop()


def test_a_signal_reply_names_the_signers_own_step_before_anothers():
    """On a graph several parties move, the reply to a signal named another's verdict first while the signer's own
    taken work stood unnamed (the dev graph, 2026-11-20); another's step is named only when none is the signer's."""
    e = make_engine(check_interval=10_000)
    e.start()
    T.create_task(e, "root", {"description": "r", "criteria": [criterion("c", "C"), criterion("d", "D")]},
                  assignee="boss")
    T.decompose(e, "root", [{"task_id": "a", "spec": {"description": "a", "criteria": [criterion("a1", "A")]},
                             "assignee": "ua", "covers": ["c"]},
                            {"task_id": "b", "spec": {"description": "b", "criteria": [criterion("b1", "B")]},
                             "assignee": "ub", "covers": ["d"]}], accepted_risks=REGISTER)
    T.signal(e, "a", "ACCEPT", "ua")
    T.signal(e, "a", "DELIVER", "ua", result="did it")
    out = T.signal(e, "b", "ACCEPT", "ub")
    assert "'b'" in out["next"] and "EXECUTE" in out["next"] and "next_is_mine" not in out, out
    e.stop()


def test_a_signal_reply_keeps_a_next_that_names_no_node(monkeypatch):
    """A frontier answer naming no node — the graph working, stuck, joining — raised in the reply after "yours first"
    and the door swallowed it: the signal came back with no `next` at all (second critic over 3d28080)."""
    e = make_engine(check_interval=10_000)
    monkeypatch.setattr(e, "next_steps", lambda *a, **k: {"complete": False, "steps": [],
                                                          "directive": "Nothing to take right now"})
    assert T.next_for(e, "ub", about="b") == {"next": "Nothing to take right now"}
