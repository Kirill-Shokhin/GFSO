"""His goal delivered, in every cell of: who executes it × who checks it × where its validation stands × whose hand records
lie on the delivery. In each, over the real engine and the page's own `actions()`:

- every move his step, `/actions` and his page offer him is one the door takes — a record offered to him, with the PASS he
  would then sign;
- its moves on an undecided delivery name his own record exactly where the doors take it and then his PASS, whoever reads
  them and in whatever state, as made under his name; and a hand's record is never called the validator's;
- wherever the doors would take his record and then his PASS to DONE, his page offers the way to it: «Record verdict» or
  «Pass». One exception, his own word («я же не валидатор?», 12-02): while the check still waits on a machine — the validator
  still to answer, or the system's answer to what it left undecided not given yet — no record is asked of him;
- where the check of a goal the system accepts waits on him, his step says it is his.

The cells are generated. Each move is made at its real door on the cell as it stands, and the cell put back after it."""
from __future__ import annotations

import copy
import itertools
import json
import re
from datetime import datetime, timedelta

import pytest

import gfso.tools as T
import gfso.validate as V
from gfso import tools_llm as TL
from gfso.config import Principal
from gfso.core.protocol.procedure import probe_id
from gfso.core.types import AgentId, State
from gfso.signin import PAGE
from tests.support import until
from tests.test_a_seam_he_issues_is_checked_by_the_validator import _as, _home  # noqa: F401
from tests.test_the_pages_moves_as_the_canon_has_them import run as in_node
from tests.undecided import KA, ROOT, Run, held_by, kept, reissue, report

EXECUTORS = ("llm-executor", "human", "external")
CHECKERS = ("the validator", "the validator, he accepting", "himself", "a named party")
VALIDATION = ("still to answer", "undecided, not swept yet", "left to him", "PASS", "FAIL", "bound lapsed")
OTHER, VAL, PARTY = "engineering", "val-1", "outside"
HIS, OTHERS = ("user", "PASS"), (OTHER, "PASS")
RECORDS = {"none": (), "his": (HIS,), "another agent's PASS": (OTHERS,), "another agent's FAIL": ((OTHER, "FAIL"),),
           "the validator's name by hand": ((VAL, "PASS"),), "his, then another's PASS": (HIS, OTHERS),
           "his, then another's FAIL": (HIS, (OTHER, "FAIL"))}


def _by(who: str, verb: str, e, *a, **kw) -> dict:
    """`verb` made through `who`'s own door: the person's page, or an agent's connection."""
    with _as(PAGE if who == "user" else Principal(who, (who,), f"tok-{who}", "token")):
        out = TL.TOOLS[verb](e, *a, **kw) or {}
    e.wait_idle()
    return out


def _records(e, who: str, verdict: str) -> bool:
    """`who`'s hand record: the pinned check run, and what it showed. Taken?"""
    (at,) = (probe_id("ka", p) for p in e.graph.get_task(ROOT).spec.criteria[0].check)
    seen = {"note": "ran it: printed 1", "ran": [at], "held": [at]} if verdict == "PASS" else {"note": "ran it: printed 2", "ran": [at]}
    return bool(_by(who, "record_verdict", e, "root", verdict, observed={"ka": seen},
                    failed_criteria=["ka"] if verdict == "FAIL" else None).get("recorded"))


def _delivered(tmp_path, executor: str, checker: str) -> Run:
    """The goal in `executor`'s hands, its check `checker`'s, delivered."""
    run = Run(tmp_path, KA, part=False, goal=held_by("colleague", executor), deliver=False)
    e = run.e
    e.workforce.publish_roster({**e.workforce.roster(), PARTY: "external"})
    if checker != "the validator":
        e.hand_the_goal(ROOT, "user", "user")
        e.set_checker(ROOT, {"himself": "self", "a named party": PARTY}.get(checker, "validator"), AgentId("user"), "", True)
    if checker == "a named party":
        e.hand_the_goal(ROOT, "system", "user")
    # …on a committed tree where a machine's work goes to the validator, as the product delivers it; elsewhere a tree is not
    # taken before its check, and the work comes as said
    run.deliver() if (executor, checker) == ("llm-executor", "the validator") else run.delivered_by_hand("colleague")
    run.machine(reissue(kept(KA)))
    return run


def _validated(run: Run, checker: str, stands: str) -> None:
    """Its validation brought to where it `stands`, a verdict by whoever checks it."""
    if stands in ("PASS", "FAIL"):
        if checker == "a named party":
            assert _records(run.e, PARTY, stands)
        else:
            ran = {"behaviour": "prints 1", "command": "test -d . && echo 1", "expect": "1", "printed": "1", "held": True}
            run.e.record_exec_verdict(ROOT, stands, ["ka"] if stands == "FAIL" else [], VAL, per_criterion=[
                {"criterion": "ka", "verdict": "pass", "evidence": "ran it", "divergences": [], "unobserved": [], "probe": [ran]}]
                if stands == "PASS" else None)
    elif stands != "still to answer":
        run.validated(report(ka=["mixed case was not probed"]))
        if stands != "undecided, not swept yet":
            run.swept()
        if stands == "bound lapsed":
            run.lapse()
    assert run.state() == (State.ESCALATED if stands == "bound lapsed" else State.VALIDATING)
    if checker == "the validator":
        assert run.e.left_to_him(ROOT) is (stands in ("left to him", "bound lapsed")), stands


class Cell:
    """The project as it stands, put back after every move tried on it."""

    def __init__(self, e, validator):
        self.validator = validator
        self.e, self.store, self.log, self.tried = e, e.graph._storage._s, e._audit, {}
        self.was = copy.deepcopy(self._held())

    def _held(self) -> tuple:
        """What the engine's store and its log hold."""
        return ({k: v for k, v in vars(self.store).items() if isinstance(v, (dict, list))},
                {k: v for k, v in vars(self.log).items() if isinstance(v, (dict, list))})

    def back(self) -> None:
        """As it was."""
        for of, was in zip((self.store, self.log), copy.deepcopy(self.was)):
            vars(of).update(was)

    def takes(self, move: tuple) -> bool:
        """Does the door take `move` of his here? Made, and undone."""
        if move not in self.tried:
            self.tried[move] = bool(self._made(*move))
            self.back()
        return self.tried[move]

    def _made(self, verb: str, signal=None) -> bool:
        """One move of his on his page."""
        e = self.e
        if verb == "record_verdict":     # …offered as how he accepts it: with the PASS he then signs
            return _records(e, "user", "PASS") and self._made("signal", "PASS") and e.graph.get_state(ROOT) == State.DONE
        if verb == "validate_result":    # …refused, or a run that answers what it answers
            with _as(PAGE):
                return not T.is_refusal(V.validate_result(e, "root", _llm=self.validator))
        if signal == "ASSIGN":           # …whose door is `revise`, as `/actions` says beside it
            verb = "revise"
        kw = {"signal": lambda: ("signal", (signal,), {"failed_criteria": ["ka"]} if signal == "FAIL" else {}),
              "edit_criteria": lambda: (verb, ([{**KA, "description": "A holds; case does not matter"}],), {}),
              "revise": lambda: (verb, (), {"deadline": (datetime.now() + timedelta(days=2)).isoformat(timespec="seconds")}),
              "set_checker": lambda: (verb, ("validator" if e.checker(ROOT) == "self" else "self",), {})}[verb]()
        out = _by("user", kw[0], e, "root", *kw[1], **kw[2])
        return not T.is_refusal(out) and not out.get("confirm_needed")


#: a button of his page → the move it makes
BUTTONS = {"Pass": ("signal", "PASS"), "Fail": ("signal", "FAIL"), "Cancel": ("signal", "CANCEL"), "Edit": ("edit_criteria",),
           "Record verdict": ("record_verdict",)}


def _in_the_step(step: dict) -> set:
    """The moves his step offers him: its call, and each its words name."""
    said = {("signal", s) if v == "signal" else (v,) for v, a in re.findall(r"`(\w+)\(task_id=root([^`]*)", step["directive"])
            for s in (re.findall(r"PASS|FAIL|CANCEL", a) if v == "signal" else [None])}
    call = step.get("call") or {}
    return {m for m in said if not m[0].startswith("get_")} | (
        {("signal", call["signal"]) if call["verb"] == "signal" else (call["verb"],)} if call else set())


def _served(e) -> dict:
    """What his page is served of the goal."""
    with _as(PAGE):
        d, acts = T.task_read(e, "root"), T.available_actions(e, "root", "*")
        return {"d": d, "acts": acts, "vr": TL.TOOLS["get_verdict"](e, "root"),
                "steps": [s for s in T.next_steps(e)["steps"] if s["task_id"] == "root"]}


def _drawn(tmp_path, served: list) -> list:
    """The buttons `panel.js` `actions()` draws over each, in one process."""
    data = tmp_path / "served.json"
    data.write_text(json.dumps(served, default=str), encoding="utf-8")
    return in_node(tmp_path, f"""import {{readFileSync}} from 'node:fs';
const {{S}} = await import(page('state.js')); const {{actions}} = await import(page('panel.js'));
S.me = {{name: 'user', signs_as: ['user'], names: ['user']}};
say(JSON.parse(readFileSync({json.dumps(str(data))}, 'utf-8')).map(({{d, acts, vr, steps}}) => {{
    S.tasks = [d]; S.mySteps = new Map([['root', steps]]);
    return [...actions({{d, acts, vr}}).matchAll(/<button[^>]*>([^<]*)</g)].map(m => m[1]); }}));""")


@pytest.mark.parametrize("executor,checker", itertools.product(EXECUTORS, CHECKERS))
def test_the_offer_and_the_door_agree(tmp_path, executor, checker):
    cells, served, parted = [], [], []
    for n, stands in enumerate(VALIDATION):
        (at := tmp_path / str(n)).mkdir()
        run = _delivered(at, executor, checker)
        _validated(run, checker, stands)
        whole = Cell(run.e, run.validator)
        for name, records in RECORDS.items():
            for who, verdict in records:
                _records(run.e, who, verdict)
            here = Cell(run.e, run.validator)
            # …the check still a machine's: the validator's own answer — it runs again where another's record took its
            # verdict's place (`test_a_validator_overlaid_by_a_hand_answers_again`) —, or the system's on what it left
            # undecided, asked no more once a verdict lies there
            pends = checker == "the validator" and (stands in ("still to answer", "PASS")
                                                    or stands == "undecided, not swept yet" and not records)
            s = _served(run.e)
            offered = {("signal", a) for a in s["acts"]["actions"] if s["acts"]["may"][a] == "user"}
            for step in s["steps"]:
                offered |= _in_the_step(step) if step.get("mine") else set()
            said, rec = " ".join(st["directive"] for st in s["steps"]), run.e.current_exec_verdict(ROOT) or {}
            accepts, lifts = here.takes(("record_verdict",)), {m.verb: m.say for m in run.e.undecided_lifts(ROOT)}
            if ("record_verdict" in lifts) != accepts or "`record_verdict(" in said and not accepts:
                parted.append(((stands, name), "his record offered", lifts, "taken", accepts))
            if s["d"]["my_record"]["asks_him"] and checker != "himself" and not any(st.get("mine") for st in s["steps"]):
                parted.append(((stands, name), "his to check, and the step another's", said))
            if "under the person's name" not in lifts.get("record_verdict", "under the person's name"):
                parted.append(((stands, name), "whose name is not said", lifts))
            if rec.get("by_hand") and "the validator's verdict" in said:
                parted.append(((stands, name), "a hand's record called the validator's", said))
            cells.append(((stands, name), pends, {m: here.takes(m) for m in offered}, accepts,
                          {b: here.takes(m) for b, m in BUTTONS.items()}))
            served.append(s)
            whole.back()
        run.e.stop()
    assert len(cells) == len(VALIDATION) * len(RECORDS)
    for (cell, pends, offered, accepts, taken), buttons in zip(cells, _drawn(tmp_path, served)):
        parted += [(cell, "offered and refused", m) for m, ok in offered.items() if not ok]
        parted += [(cell, "drawn and refused", b) for b in buttons if not taken[b]]
        if accepts and not pends and not {"Record verdict", "Pass"} & set(buttons):
            parted.append((cell, "taken and not drawn", buttons))
        if pends and "Record verdict" in buttons:
            parted.append((cell, "drawn while the check is a machine's", buttons))
    assert not parted, "\n".join(map(str, parted))


@pytest.mark.parametrize("stands,name", itertools.product(("still to answer", "PASS"), RECORDS))
def test_a_validator_overlaid_by_a_hand_answers_again(tmp_path, monkeypatch, stands, name):
    """Nothing is asked of him there because the system closes the goal by itself, whatever hands recorded on it."""
    run = Run(tmp_path, KA, part=False)
    run.machine(reissue(kept(KA)))
    _validated(run, "the validator", stands)
    for who, verdict in RECORDS[name]:
        _records(run.e, who, verdict)
    run.validator.answers = (report(ka="pass"),)
    d = run.dispatcher(monkeypatch)
    until(lambda: (d.dispatch_once(), run.e.wait_idle(), run.state() == State.DONE)[-1], every=0.05)
    run.e.stop()
