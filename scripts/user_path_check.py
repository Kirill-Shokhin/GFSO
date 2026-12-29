"""The person's everyday path, run end to end on the live server: a small task said in words, AUTO, every role on one
model, the system's own plan, the go, the root's verdict, and the result landed as `gfso/<project>/accepted` in the
task's repository. Prints `user_path=PASS` only when the root is DONE on its validator's PASS and the accepted branch
holds the accepted commit; any other end prints `user_path=STOP` with where it stopped and what the run hands back.

    python scripts/user_path_check.py [--model claude-haiku-5-5] [--minutes 40] [--words FILE]
    python scripts/user_path_check.py --wait <project>      # the reads only: the verdict and the landing

Every call goes through `gfso run`, the verbs a client calls over MCP, against the server on :8000. The moves sign with
the console the script runs under, so the first form runs in the console's foreground; `--wait` reads only. The task's
repository is made under this checkout's `.tmp/`.
"""
import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

WORDS = ("Сделай маленькую утилиту на питоне: python exts.py КАТАЛОГ печатает, сколько файлов с каждым расширением лежит "
         "в этом каталоге без подкаталогов, самые частые сверху, при равенстве по алфавиту; файлы без расширения считает "
         "отдельной строкой.")
HOME = Path(__file__).resolve().parents[1]


def gfso(project, *args):
    p = subprocess.run(["gfso", "run", *args, f"project={project}"], capture_output=True, text=True, encoding="utf-8")
    try:
        return p.returncode, json.loads(p.stdout)
    except ValueError:
        return p.returncode, {"raw": p.stdout[-2000:], "stderr": p.stderr[-2000:]}


def stop(t0, where, out):
    print(json.dumps(out, ensure_ascii=False, default=str)[:4000])
    print(f"user_path=STOP at={where} minutes={(time.time() - t0) / 60:.1f}")
    sys.exit(1)


def until(t0, bound, call, done, where):
    while True:
        rc, out = call()
        if done(rc, out):
            return out
        if time.time() - t0 > bound:
            stop(t0, f"{where} (bound)", out)
        time.sleep(15)


def start(o, t0, bound):
    words = Path(o.words).read_text(encoding="utf-8").strip() if o.words else WORDS
    P = "user-path-" + time.strftime("%Y%m%d-%H%M%S")
    if o.workdir:
        W = Path(o.workdir).resolve()
    else:
        W = HOME / ".tmp" / P
        W.mkdir(parents=True)
        for c in (["init", "-q"], ["-c", "user.name=p", "-c", "user.email=p@p", "commit", "-q", "--allow-empty", "-m", "start"]):
            subprocess.run(["git", *c], cwd=W, check=True)
    print(f"project={P} workdir={W}", flush=True)
    for n in (1, 2):
        rc, out = gfso(P, "register_agent", f"{P}-exec-{n}", "llm-executor", f"model={o.model}", f"workdir={W}",
                       "execution=default")
        if rc:
            stop(t0, "register_agent", out)
    for step in (["set_mode", "auto", f"system_model={o.model}", f"workdir={W}"], ["plan", f"request={words}"]):
        rc, out = gfso(P, *step)
        if rc:
            stop(t0, step[0], out)
    h = out.get("writing")
    out = until(t0, bound, lambda: gfso(P, "plan", f"writing={h}"),
                lambda rc, x: rc or x.get("path") or x.get("error"), "plan writing")
    if not out.get("path"):
        stop(t0, "plan written", out)
    print(f"plan={out['path']} minutes={(time.time() - t0) / 60:.1f}", flush=True)
    rc, out = gfso(P, "auto_decompose", f"plan={out['path']}")
    if rc:
        stop(t0, "go", out)
    print(f"go minutes={(time.time() - t0) / 60:.1f}", flush=True)
    return P, W


def wait(P, W, t0, bound):
    t = until(t0, bound, lambda: gfso(P, "get_task", "root"),
              lambda rc, x: x.get("state") in ("DONE", "ABANDONED", "ESCALATED"), "run")
    _, v = gfso(P, "get_verdict", "root")
    if not (t.get("state") == "DONE" and v.get("verdict") == "PASS"):
        _, n = gfso(P, "next_steps", "root")
        stop(t0, f"root {t.get('state')}", {"verdict": v, "next_steps": n})
    ref = f"gfso/{P}/accepted"
    landed = until(t0, bound, lambda: (0, subprocess.run(["git", "rev-parse", "--verify", "-q", ref], cwd=W,
                                                         capture_output=True, text=True).stdout.strip()),
                   lambda rc, x: bool(x), "landing")
    print(f"user_path=PASS project={P} accepted={landed[:12]} minutes={(time.time() - t0) / 60:.1f}")


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--model", default="claude-haiku-5-5")
    a.add_argument("--minutes", type=float, default=40)
    a.add_argument("--words")
    a.add_argument("--wait", metavar="PROJECT")
    a.add_argument("--workdir", help="an existing repository to work in instead of a fresh empty one")
    o = a.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")      # a verdict's ⊥ is not in a Windows console's code page
    t0, bound = time.time(), o.minutes * 60
    if o.wait:
        wait(o.wait, Path(o.workdir).resolve() if o.workdir else HOME / ".tmp" / o.wait, t0, bound)
    else:
        wait(*start(o, t0, bound), t0, bound)


if __name__ == "__main__":
    main()
