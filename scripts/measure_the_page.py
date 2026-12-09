"""The whole page's load and a signal's answer, timed as the person meets them, against the bound his words set: the page
«сотни мс … для всей страницы», the signal not «5 секунд на запись сигнала» — under 1 s each.

    python scripts/measure_the_page.py --db <data>/<project>.db [--tree <checkout>] [--node <id>] [--rounds 3]
    python scripts/measure_the_page.py --url http://127.0.0.1:8000 --project <name> (--node <id> | --no-move) [--rounds 3]

It serves `--tree`'s code (default: this checkout) from a child process of its own, on an ephemeral port, over a copy of
`--db` it makes in a temporary home and removes once the child is gone — the live server and its graph are never touched,
and nothing of it outlives the run. No credential is in that home: nothing it wakes can call a model.

A load is timed from navigation until the graph holds its nodes, the header its goal and the run deck its strip and sum;
then the network is let fall quiet and every response it carried is counted. Cold is the first load in a fresh browser
(Playwright's bundled Chromium, headless, a throwaway profile — never a branded one, which locks the person's account),
warm the next in the same browser; one pair a round, the bound on their medians.

Each round opens with moves, so the page is read in the state a move leaves: the person's BLOCK of `--node` (default: the
first EXECUTING node the page's door lets him block) and the RESOLVE_BLOCK returning it, sent through the page's own door
(`/api/run/signal`), each timed from send to answer — the median of them all against the bound.

`--url` measures a server already RUNNING there, in the state the person meets it: no child, no copy, its graph's own
project (`--project`). A move there is a move in the person's graph, so it is sent only on the node `--node` names —
never one picked by the script (on the development graph the pick was the person's own stream node) — and `--no-move`
times the loads alone."""
import argparse
import contextlib
import os
import shutil
import socket
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

BOUND_MS = 1000
DRAWN = """() => { const q = s => document.querySelector(s)?.innerHTML.trim(), cy = document.getElementById('cy')?._cyreg?.cy;
    return !!(cy && cy.nodes().length && q('#hd-goal') && q('#deck .dk-strip') && q('#deck .dk-sum')) }"""
QUIET_S = 1.0
SIGNAL = """async ([project, node, body]) => {
    const t = performance.now(), r = await fetch('/api/run/signal?project=' + encodeURIComponent(project), {
        method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({task_id: node, ...body})});
    return [Math.round(performance.now() - t), await r.json()] }"""
BLOCK = {"signal": "BLOCK", "reason": "page measure: a wait outside the graph"}
RESOLVE = {"signal": "RESOLVE_BLOCK", "action": "page measure: the wait answered", "external": True}


@contextlib.contextmanager
def copied(db: Path):
    """A temporary home holding a copy of `db` (its WAL's pages with it, the live file only read) — gone on exit."""
    with tempfile.TemporaryDirectory(prefix="gfso-measure-") as home:
        data = Path(home, "data")
        data.mkdir()
        src, dst = sqlite3.connect(f"file:{db}?mode=ro", uri=True), sqlite3.connect(data / db.name)
        src.backup(dst)
        src.close(), dst.close()
        (data / "active_project").write_text(db.stem, encoding="utf-8")
        if (agents := db.parent / "agents_e3.json").exists():
            shutil.copy(agents, data / "agents.json")
        # …and the plan file last written for it, as the page reads it (`GET /api/plan`): without it the copy answered {}
        # in 23 ms where the live server took 412
        if (plan := db.parent / "plans" / "kept" / "written" / f"{db.stem}.json").exists():
            (kept := data / "plans" / "kept" / "written").mkdir(parents=True)
            shutil.copy(plan, kept)
        yield home
    print(f"the copy {'is LEFT at ' + home if os.path.exists(home) else 'is removed'}")


@contextlib.contextmanager
def served(tree: str, home: str):
    """`tree`'s server app over `home`, in this process on an ephemeral port: yields its base url."""
    for k in [k for k in os.environ if k.startswith("GFSO_")]:
        del os.environ[k]
    data = Path(home, "data")
    os.environ.update(GFSO_HOME=home, GFSO_DATA_DIR=str(data), GFSO_AGENTS_PATH=str(data / "agents.json"),
                      GFSO_STORAGE="sqlite", GFSO_AUTOEXIT="0", GFSO_VALIDATE_INTERNAL="0", GFSO_L2_GATE="1")
    sys.path.insert(0, tree)
    import uvicorn
    from gfso import config
    from gfso.api.server import app
    assert Path(sys.modules["gfso"].__file__).is_relative_to(Path(tree).resolve()), sys.modules["gfso"].__file__
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    web = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error", **config.UVICORN))
    run = threading.Thread(target=web.run, daemon=True)
    run.start()
    try:
        while not web.started:
            time.sleep(0.02)
        yield f"http://127.0.0.1:{port}"
    finally:
        web.should_exit = True
        run.join(30)


def profiled(prof: dict, drawn_ms: int) -> None:
    """Where the page's main thread went until it was drawn: busy ms by script and by function (self time), from a CPU
    profile of the load."""
    nodes = {n["id"]: n for n in prof["nodes"]}
    by_fn, by_url, t, idle = {}, {}, prof["startTime"], 0.0
    for nid, dt in zip(prof["samples"], prof["timeDeltas"]):
        t += dt
        cf = nodes[nid]["callFrame"]
        if cf["functionName"] in ("(idle)", "(program)", "(garbage collector)") and not cf["url"]:
            if cf["functionName"] == "(idle)":
                idle += dt
            key = cf["functionName"]
        else:
            key = f"{cf['url'].rsplit('/', 1)[-1]}:{cf['functionName'] or '(anon)'}:{cf['lineNumber'] + 1}"
        by_fn[key] = by_fn.get(key, 0) + dt
        by_url[key.split(":")[0]] = by_url.get(key.split(":")[0], 0) + dt
    span = (prof["endTime"] - prof["startTime"]) / 1000
    print(f"  profile of {span:.0f} ms (drawn at {drawn_ms}): idle {idle / 1000:.0f} ms")
    for name, us in sorted(by_url.items(), key=lambda x: -x[1])[:8]:
        print(f"    {name or '(native)':<40} {us / 1000:>6.0f} ms")
    for name, us in sorted(by_fn.items(), key=lambda x: -x[1])[:25]:
        print(f"      {name:<60} {us / 1000:>6.0f} ms")


def load(browser_ctx, url: str, profile: bool = False) -> dict:
    """One load: ms to the page drawn, and each response the load carried (path, start and duration ms, bytes); with
    `profile`, the main thread's CPU profile until drawn, printed."""
    page, seen, done = browser_ctx.new_page(), [], {}
    page.set_viewport_size({"width": 1600, "height": 1000})
    page.on("request", lambda r: seen.append((r, time.perf_counter())))
    page.on("requestfinished", lambda r: done.__setitem__(r, time.perf_counter()))
    if profile:
        cdp = browser_ctx.new_cdp_session(page)
        cdp.send("Profiler.enable")
        cdp.send("Profiler.setSamplingInterval", {"interval": 200})
        cdp.send("Profiler.start")
    t0 = time.perf_counter()
    page.goto(url, wait_until="commit")
    page.wait_for_function(DRAWN, timeout=120_000, polling=20)
    drawn = time.perf_counter() - t0
    if profile:
        profiled(cdp.send("Profiler.stop")["profile"], round(drawn * 1000))
    while time.perf_counter() - max([t for _, t in seen] + list(done.values())) < QUIET_S:
        page.wait_for_timeout(100)
    base = url.split("/?")[0]
    reqs = [{"path": r.url[len(base):][:80], "start": round((s - t0) * 1000), "ms": round((done[r] - s) * 1000),
             "bytes": len(r.response().body())} for r, s in seen if r in done]
    page.close()
    return {"ms": round(drawn * 1000), "bytes": sum(q["bytes"] for q in reqs), "reqs": reqs}


def signal(page, project: str, node: str, body: dict) -> tuple:
    return page.evaluate(SIGNAL, [project, node, body])


def the_node(page, project: str) -> str:
    """The first EXECUTING node its own issuer holds (so one party both blocks and resolves it) whose BLOCK the page's door
    takes, returned where it stood."""
    nodes = page.evaluate("async p => (await (await fetch('/api/graph?project=' + p)).json()).nodes", project)
    held = {x["id"]: x.get("assignee") for x in nodes}
    for n in (x["id"] for x in nodes if x.get("state") == "EXECUTING" and held.get(x.get("parent_id")) == x.get("assignee")):
        if signal(page, project, n, BLOCK)[1].get("accepted"):
            signal(page, project, n, RESOLVE)
            return n
    raise SystemExit("no EXECUTING node takes the person's BLOCK: name one with --node")


def moves_ms(browser_ctx, base: str, project: str, node: str | None) -> tuple:
    """(node, [(signal, ms)]): a BLOCK of `node` and the RESOLVE_BLOCK that returns it, through the page's own door."""
    page = browser_ctx.new_page()
    page.goto(f"{base}/", wait_until="domcontentloaded")
    node = node or the_node(page, project)
    got = [(b["signal"], *signal(page, project, node, b)) for b in (BLOCK, RESOLVE)]
    page.close()
    for sig, _, answer in got:
        if not answer.get("accepted"):
            raise SystemExit(f"the {sig} of {node} was refused: {answer}")
    return node, [(sig, ms) for sig, ms, _ in got]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--db", type=Path, help="the project's graph, copied: its name is the project's")
    ap.add_argument("--tree", default=str(Path(__file__).resolve().parents[1]), help="the checkout whose code serves")
    ap.add_argument("--url", help="a running server to measure as it stands, instead of a copy served here")
    ap.add_argument("--project", help="with --url: the project whose page is loaded")
    ap.add_argument("--node", help="an EXECUTING node the person holds and issues: BLOCKed and resolved each round")
    ap.add_argument("--no-move", action="store_true", help="the loads alone, no move before them")
    ap.add_argument("--rounds", type=int, default=3)
    ap.add_argument("--profile", action="store_true", help="each cold load's main thread profiled: where its time went")
    ap.add_argument("--home", help=argparse.SUPPRESS)   # the copy's home: the child that serves it is handed it
    a = ap.parse_args()
    if a.url:
        if not a.project:
            ap.error("--url needs --project: a running server holds many")
        if not (a.node or a.no_move):
            ap.error("--url moves only on a node named: give --node, or --no-move for the loads alone")
        measure(a.url.rstrip("/"), a.project, a.node, not a.no_move, a.rounds, a.profile)
        return
    if not a.db:
        ap.error("--db or --url is required")
    if not a.home:
        # …served by a child process, so every handle on the copy is gone with it before the copy is removed
        with copied(a.db.resolve()) as home:
            code = subprocess.run([sys.executable, __file__, *sys.argv[1:], "--home", home]).returncode
        sys.exit(code)
    with served(a.tree, a.home) as base:
        measure(base, a.db.stem, a.node, not a.no_move, a.rounds, a.profile)


def measure(base: str, project: str, node: str | None, move: bool, rounds: int, profile: bool = False) -> None:
    """`rounds` pairs of loads of `project`'s page at `base` — each after a move of `node`'s where `move` —, and their
    medians against the bound."""
    runs, sig = {"cold": [], "warm": []}, []
    with sync_playwright() as p:
        url = f"{base}/?project={project}"
        for _ in range(rounds):
            browser = p.chromium.launch(headless=True)
            if move:
                ctx = browser.new_context()
                node, moved = moves_ms(ctx, base, project, node)
                for name, ms in moved:
                    sig.append(ms)
                    print(f"signal {name} of {node}: {ms} ms")
                ctx.close()
            ctx = browser.new_context()
            for kind in runs:
                runs[kind].append(r := load(ctx, url, profile and kind == "cold"))
                print(f"{kind} {r['ms']} ms {r['bytes']} bytes {len(r['reqs'])} requests")
            browser.close()
    median_cold = sorted(runs["cold"], key=lambda r: r["ms"])[len(runs["cold"]) // 2]
    before = [q for q in median_cold["reqs"] if q["start"] + q["ms"] <= median_cold["ms"]]
    after = [q for q in median_cold["reqs"] if q not in before]
    print(f"the median cold load drawn at {median_cold['ms']} ms waited on, last to end (path, start ms, ms, bytes):")
    for q in sorted(before, key=lambda q: -q["start"] - q["ms"])[:10]:
        print(f"  {q['path']:<70} {q['start']:>6} {q['ms']:>6} {q['bytes']:>9}")
    print(f"  ...and after it was drawn {len(after)} requests, {sum(q['bytes'] for q in after)} bytes")
    med = {k: statistics.median(r["ms"] for r in v) for k, v in runs.items()}
    print(f"median cold {med['cold']:.0f} ms, warm {med['warm']:.0f} ms; bytes a load {median_cold['bytes']}")
    print(f"page_under_1s={max(med.values()) < BOUND_MS}")
    if sig:
        print(f"median signal {statistics.median(sig):.0f} ms, slowest {max(sig)} ms")
        print(f"signal_under_1s={statistics.median(sig) < BOUND_MS}")


if __name__ == "__main__":
    main()
