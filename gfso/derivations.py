"""How a writer's `derivations` run: each `derived_by` where only its probe's pinned inputs stand, never the work under test.

The rule that asks for them is the engine's (`engine.blind`); every door that carries a writer's act — the issuer's moves,
a party's revise / edit_criteria / signal / decompose, a planner's spec landed (`build_graph_live`) — hands them to it
here (`deriving`), so the rule stays one and the runner stays above the engine, where executions live."""
from __future__ import annotations

import contextlib
import re
import subprocess
from pathlib import Path
from typing import Callable, Optional

from gfso.adapters.execution import LocalExecution, on_host
from gfso.adapters.hostpython import Unlent, lend_interpreter
from gfso.config import work_env
from gfso.core.protocol.procedure import materialize_inputs, probe_id, probe_key
from gfso.core.types import IN_THE_WORKS_PATH, INPUTS_TOKEN
from gfso.engine.blind import DERIVE
from gfso.executions import before_consent, execution_at, in_a_turn, turns_execution
from gfso.roster import default_agents
from gfso.workspaces import validator_workdir

#: Seconds a derivation of a re-pinned expectation may run.
DERIVE_TIMEOUT_S = 60


def _derived(command: str, criterion, probe, execution=None) -> tuple[Optional[str], str]:
    """(what the command printed, '') run in an EMPTY place holding only the probe's pinned inputs — where the project's
    work runs, so a value is derived on the platform its check is decided on — or (None, why it could not run — with
    its exit code and the tail of what it printed and of its stderr, so the next answer knows what to change)."""
    ex = execution or LocalExecution()
    if not (bash := ex.shell()):
        return None, "could not run: no `bash` here"
    with ex.scratch("gfso-derive-", system=True) as tmp:
        try:
            laid = materialize_inputs((criterion,), Path(tmp) / "inputs", ex.files)
        except ValueError as e:
            return None, f"could not lay down the probe's inputs ({e})"
        cmd = command.replace(INPUTS_TOKEN, laid.get(probe_id(criterion.name, probe), Path(tmp)).as_posix())
        # …on this host a planner's command runs apart from the person's interpreter, as a validator's does (`work_env`)
        try:
            here = {"env": work_env(str(Path(tmp) / "run"), host=True)} if on_host(ex) and lend_interpreter(
                str(Path(tmp) / "run"), ex) else {}
        except Unlent as e:
            return None, f"could not run: {e}"
        try:
            p = ex.session(tmp).run([bash, "-c", IN_THE_WORKS_PATH + cmd], cwd=tmp, timeout=DERIVE_TIMEOUT_S,
                                    **here)   # a proposed command: its own container
        except (OSError, subprocess.TimeoutExpired) as e:
            return None, f"did not finish ({type(e).__name__})"
        if p.returncode:
            return None, (f"exited {p.returncode}, not 0, printing {p.stdout.strip()[-200:]!r}, "
                          f"its stderr {p.stderr.strip()[-200:]!r}")
        return p.stdout, ""


def _runs_the_work(how: str, probe, places) -> Optional[str]:
    """What of the work under test a derivation names — a place the work stands in, or a program the probe runs from it
    (`./x`) — or None. The empty place it runs in hides nothing a path reaches (critic over the first form: an absolute
    path to the engine under test passed the rule unchanged)."""
    text = how.replace("\\", "/")
    named = {s for w in places if w for s in (str(Path(w).resolve()).replace("\\", "/"), str(w).replace("\\", "/"))}
    if hit := next((w for w in named if w in text), None):
        return f"the work's place `{hit}`"
    progs = set(re.findall(r"(?:^|[\s;&|(])\./([\w.+-]+)", probe.command or ""))
    return next((f"`{x}`, which the probe runs from the work" for x in progs
                 if re.search(rf"(?:^|[\s/;&|(]){re.escape(x)}\b", text)), None)


def derivation(given, where: Callable[[], tuple] = lambda: ((), None)):
    """The writer's `derivations` as a door hands them to the rule (`blind.DERIVE`): (criterion, probe) → what its
    `derived_by` printed where only the probe's pinned inputs stand, or None with why — none named for it, one that runs
    the work under test (`_runs_the_work`), one that did not run. `where()`: (the places the work stands in, the
    execution its project runs in), read once and only when a derivation is asked."""
    by = {(str(d.get("criterion", "")), probe_key(d.get("probe"))): str(d.get("derived_by", ""))
          for d in given or () if isinstance(d, dict)}
    read: list = []

    def derive(c, p) -> tuple[Optional[str], str]:
        """What the `derived_by` named for this probe printed, or None with why."""
        how = by.get((c.name, probe_key(p.command)), "")
        if not how.strip():
            return None, "no `derived_by` for this probe (named by its command exactly as pinned)"
        if not read:
            read.append(where())
        places, execution = read[0]
        if used := _runs_the_work(how, p, places):
            return None, f"its derivation `{how[:120]}` runs the work under test — {used}"
        out, why = _derived(how, c, p, execution)
        return (out, "") if out is not None else (None, f"its derivation `{how[:120]}` {why}")
    return derive


@contextlib.contextmanager
def deriving(given, where: Callable[[], tuple] = lambda: ((), None)):
    """The act made inside carries its writer's `derivations` to the rule (`blind`)."""
    token = DERIVE.set(derivation(given, where))
    try:
        yield
    finally:
        DERIVE.reset(token)


def deriving_at(engine, node, given):
    """`deriving` at a door that knows only the node: where its work stands, and where a command of a version being written
    runs — a turn's in the turn's place, a chat's where its bar does (`executions.before_consent`), never the node's."""
    def where() -> tuple:
        """The node's place, and its execution."""
        agents = default_agents()
        return (validator_workdir(engine, agents, node),), (turns_execution(engine) if in_a_turn() else
                                                            execution_at(engine, before_consent(engine, agents)))
    return deriving(given, where)
