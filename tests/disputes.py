"""A goal the system accepts for the person, disputed by its executor over the text of a criterion — the goal, the plan and
the dispute of user-path-20261228-171541, its checks replaced by commands any host runs — and the parties' answers to it."""
from __future__ import annotations

import gfso.tools as T
from gfso import issuer as I
from gfso.config import CALLER, SYSTEM, Principal
from gfso.core.types import AgentId, Criteria, Signal, SignalData, Spec, State, TaskId
from gfso.core.protocol.procedure import probes_from
from gfso.tools_llm import TOOLS as LOCKED
from tests.engines import HOLDER, _FakeLLM, _engine

ROOT = TaskId("root")
#: the disputed criterion, its text as the system wrote it, the words of his it quotes, and the sentence that holds them
W, TEXT, ASKED = "Печатает N самых частых слов", "Печатаются ровно N слов.", "печатает N самых частых слов"
HIS = "Утилита python topwords.py ФАЙЛ N печатает N самых частых слов текстового файла, по одному в строке."
GOAL = f"{HIS} Слова печатаются строчными буквами."
#: the text the machine issuer proposed for it, and the dispute it answers
MIN = "Печатаются min(N, число различных слов) слов."
CANNOT = f"Критерий «{W}» невыполним: в файле из двух слов пяти нет"
OTHER = "Вывод строчными буквами"


def check(n: int, label: str = "") -> dict:
    """A pinned check whose command prints `n`."""
    return {"behaviour": label or f"prints {n}", "command": f"test -d . && echo {n}", "expect": str(n)}


#: the disputed criterion's standing check, what corrects it, the check that chooses a reading of N above the vocabulary,
#: and the other criterion's
OLD, FIXED, ADDED, LOWER = check(1), check(2), check(5), check(7)


def words(name: str, text: str, *checks: dict) -> dict:
    """A criterion as an answer states it."""
    return {"name": name, "description": text, "check": list(checks)}


def disputed(asked=ASKED, text: str = TEXT, goal: str = GOAL, reason: str = CANNOT, consent: bool = True,
             issuer: str = SYSTEM):
    """The goal issued by `issuer` — the system for him — to `exec-1` and challenged by it, after its consent or before."""
    e = _engine()
    if issuer == HOLDER:
        e.performs_in_chat(HOLDER)
    e.assign_task(ROOT, Spec(description=goal, criteria=(
        Criteria(W, text, check=probes_from({"check": [OLD]}), asked=asked),
        Criteria(OTHER, "Ни одной заглавной буквы.", check=probes_from({"check": [LOWER]}), asked="строчными буквами"))),
        AgentId("exec-1"), issuer=AgentId(issuer))
    e.wait_idle()
    if consent:
        assert T.signal(e, "root", "ACCEPT", "exec-1")["accepted"]
    challenge(e, reason)
    return e


def challenge(e, reason: str = CANNOT) -> None:
    """The executor's CHALLENGE, its consent first where the contract is offered anew."""
    if e.log_position(ROOT, new_state=State.CHALLENGED) >= 0 and e.graph.get_state(ROOT) == State.OFFERED:
        assert T.signal(e, "root", "ACCEPT", "exec-1")["accepted"]
    assert T.signal(e, "root", "CHALLENGE", "exec-1", reason=reason)["accepted"]
    e.wait_idle()


def answer(e, *criteria: dict, decision: str = "accept", shown: bool = True, node=ROOT, by: str = SYSTEM) -> dict:
    """The machine issuer's answer to the dispute on `node`, each check it states derived without the work (`shown`), and
    each standing one it leaves out shown wrong."""
    said = {(c["name"], p["command"]): p["expect"] for c in criteria for p in c["check"]}
    stood = {(c.name, p.command): f"1{p.expect}" for c in e.graph.get_task(node).spec.criteria for p in c.check}
    llm = _FakeLLM({"decision": decision, "justification": "оспорено верно", "criteria": list(criteria), "derivations": [
        {"criterion": n, "probe": cmd, "derived_by": f"expr {true} + 0"} for (n, cmd), true in {**stood, **said}.items()]
        if shown else []})
    out = I.answer_the_challenge(e, node, by, _llm=llm)
    e.wait_idle()
    return out


def contract(e, node=ROOT) -> list:
    """[(name, text, its checks' commands)] of `node` as it stands."""
    return [(c.name, c.description, [p.command for p in c.check]) for c in e.graph.get_task(node).spec.criteria]


def refused_whole(e, out: dict, was: list, bar: str) -> None:
    """`out` refused the answer by `bar`, with `block` named; the contract and the dispute stand, and it is not his yet."""
    assert out["status"] not in ("accepted", "users") and bar in out["why"] and I.TO_HIM in out["why"], out
    assert contract(e) == was and e.graph.get_state(ROOT) == State.CHALLENGED and not e.held_above(ROOT)


def asked_of_the_person(e, out: dict, was: list, *said: str) -> None:
    """`out` put the question to him with `said` in it: nothing installed, and no machine asked it again."""
    assert out["status"] == "users", out
    assert contract(e) == was and e.graph.get_state(ROOT) == State.CHALLENGED
    assert e.held_above(ROOT) and (ROOT, "dispute") not in I.open_questions(e)
    left = e.asked_of_him(ROOT)
    assert all(s in left for s in said), left


def as_the_person(act, *a, **kw):
    """`act` made through his signed-in door."""
    token = CALLER.set(Principal("user", ("user",), "tok", "token"))
    try:
        return act(*a, **kw)
    finally:
        CALLER.reset(token)


def he_signs(e, signal: str, **kw) -> None:
    """The person's own move on the goal."""
    out = as_the_person(LOCKED["signal"], e, "root", signal, "user", **kw)
    assert out.get("accepted"), out
    e.wait_idle()


def his_step(e) -> dict:
    """The one step the goal shows at his door."""
    (step,) = [s for s in as_the_person(T.next_steps, e)["steps"] if s["task_id"] == "root"]
    return step


def gate_on(monkeypatch) -> None:
    """A reading of his words hears what an answer loses (`l2_gate_on`), for the rule alone: the engine's gate stays off."""
    monkeypatch.setattr(I, "l2_gate_on", lambda graph: True, raising=False)


def lapse(e) -> None:
    """The bound of the wait the goal stands in passes: ESCALATED."""
    t = e.graph.get_task(ROOT)
    e.send_signal_sync(SignalData(signal=Signal.TIMEOUT, task_id=ROOT, visit=(t.state, t.state_entered_at)))
    e.wait_idle()
    assert e.graph.get_state(ROOT) == State.ESCALATED
