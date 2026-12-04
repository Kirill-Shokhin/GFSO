"""LIVE: a dispatched round in a container meets a refused DELIVER and lifts it in its own turn — the system's dispatcher
(the loop `auto` runs) spawns the executor (haiku) on one leaf in the project's container, and the session calls `signal`
over its own pipe into the real engine. A merge is left unfinished in its place before it starts, so its first DELIVER is
refused in the call, naming the merge; it resolves it, delivers again and reads `accepted`. One CLI process for the round,
one accepted DELIVER on the log, no "one retry", no redial, the project not stopped.

Needs Docker Desktop running, the `default` execution `gfso setup` declares, and a credential of `claude` in force. One
haiku session, cents. Run:  python tests/live/b4_signal_over_the_pipe.py
Exit 0 and `LIVE HOLDS` when it holds; anything else names what did not."""
from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
# …the run's role in the ONE roster the engine reads (`default_agents`): a private registry handed to the dispatcher alone
# was not seen by the ~30 reads that bind work to a place, which then found no execution and stopped the project
os.environ["GFSO_AGENTS_PATH"] = str(Path(tempfile.mkdtemp(prefix="b4-roster-")) / "agents.json")

import gfso.reports as R                                                        # noqa: E402
import gfso.sessions as S                                                       # noqa: E402
import gfso.tools as T                                                          # noqa: E402
from gfso.adapters.llm import headless as H                                     # noqa: E402
from gfso.core.types import Signal, State, TaskId                               # noqa: E402
from gfso.delegate import Dispatcher                                            # noqa: E402
from gfso.executions import drop_execution, where_it_runs                       # noqa: E402
from gfso.roster import default_agents                                          # noqa: E402
from tests.support import REGISTER, a_repository, make_engine                   # noqa: E402

PROJECT = f"b4-pipe-{time.strftime('%H%M%S')}"
ROOT = TaskId("root")
#: a merge left unfinished in the place: README changed on two branches, merged, the conflict standing
GIT = "git -c user.name=f -c user.email=f@f"
PLANT = (f"printf 'starter\\n' > README && git add README && {GIT} commit -qm start; {GIT} checkout -q -b side && "
         f"printf 'side\\n' > README && {GIT} commit -qam side && git checkout -q - && printf 'main\\n' > README && "
         f"{GIT} commit -qam main && ({GIT} merge side >/dev/null 2>&1 || true) && git status --short")


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="b4-") as tmp:
        a_repository(base := Path(tmp) / "ws")
        e = make_engine(validate_signals=True)
        e.start()
        e.project_name = PROJECT
        agents = default_agents()
        agents.register("exec-1", "llm-executor", workdir=str(base), project=PROJECT, execution="default",
                        model="claude-haiku-5-5")
        T.create_task(e, "root", {"description": "Write the single line `G` into `out.txt` at the top of your tree.",
                                  "accepted_risks": REGISTER,
                                  "criteria": [{"name": "g", "description": "out.txt holds the line G",
                                                "check": [{"behaviour": "out.txt holds G", "command": "cat out.txt",
                                                           "expect": "G"}]}]}, assignee="exec-1")
        planted, processes, calls = [], [], []
        fresh, opened, call = S._fresh_disk, H._opened, R.SessionCalls.__call__

        def plant(engine, agents_, cwd):              # …the dispatcher's own path, the place made: the cause laid in it
            fresh(engine, agents_, cwd)
            if cwd and not planted:
                planted.append(where_it_runs(engine, agents_).session(cwd).run(["sh", "-c", PLANT], cwd=cwd, timeout=120).stdout)
        S._fresh_disk = plant

        def starts(*a, **k):
            processes.append(time.monotonic())
            return opened(*a, **k)
        H._opened = starts

        def said(self, verb, args, *a, **k):
            out = call(self, verb, args, *a, **k)
            calls.append((verb, args, out))
            return out
        R.SessionCalls.__call__ = said
        d = Dispatcher(e, agents, poll=5, validator_runner=lambda *a, **k: None)
        try:
            end = time.monotonic() + 900
            while e.graph.get_state(ROOT) not in (State.VALIDATING, State.DONE) and time.monotonic() < end:
                d.dispatch_once()
                e.wait_idle()
                if e.parking.is_execution_parked(e.graph.get_task(ROOT)) or e.stops.paused():
                    break
                time.sleep(5)
            while d._running and time.monotonic() < end:
                time.sleep(1)
            log = [str(r.get("message")) for r in e.pipeline_log()]
            delivers = [x for x in e.audit_log(ROOT) if x.signal == Signal.DELIVER and not x.rejected]
            print("planted:", planted, "\nprocesses:", len(processes), "\ncalls:")
            for c in calls:
                print("  ", str(c)[:400])
            print("log:", *[f"\n   {line[:240]}" for line in log], "\nstop:", e.stops.paused())
            fails = [why for ok, why in (
                (planted and "UU README" in planted[0], "the merge was not planted"),
                (any(o.get("accepted") is False and "merge" in str(o.get("error")) for _, _, o in calls),
                 "no DELIVER was refused for the merge"),
                (any(o.get("accepted") is True for _, _, o in calls), "the session read no acceptance"),
                (len(delivers) == 1 and delivers[0].commit, f"{len(delivers)} accepted DELIVER(s), or no commit on it"),
                (len(processes) == 1, f"{len(processes)} CLI process(es) for the round"),
                (not any("one retry" in s or "redialled" in s for s in log), "a retry or a redial"),
                (e.stops.paused() is None, "the project was stopped"),
                (e.graph.get_state(ROOT) == State.VALIDATING, "the node is not in VALIDATING")) if not ok]
            print("LIVE HOLDS" if not fails else f"LIVE FAILS: {'; '.join(fails)}")
            return 1 if fails else 0
        finally:
            d.stop()
            e.stop()
            drop_execution(PROJECT)


if __name__ == "__main__":
    sys.exit(main())
