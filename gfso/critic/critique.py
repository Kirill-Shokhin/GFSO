"""The critic at the executor's point of §17.4 — OFFERED, EXECUTING, REWORKING: «help understand the spec; suggest a
CHALLENGE». An LLM component a party mounts on its own node (§17.8), never a role and never a check: V is the AND of the
written criteria (§2.3), and a finding lies outside them or is a suspicion of one. It enters the protocol only as its
caller's own move through a channel the twelve signals already give (§11.4 (ii)), so every finding names that channel;
it moves no state and writes no verdict (§11.3: a signal is a report). Each run is recorded on the node, where its
issuer and the person read what it found beside what went up as CHALLENGE or BLOCK (§16.9, exception 9).

The brief is the graph's, not the caller's: the goals up to the root, the person's recorded words, the criteria with
their pins, the register, the Dep edges with their producers, the split — and never the executor's report. The work
itself it opens and runs as a validator would, read-only in a copy of the node's tree (`validate.read_only_run`): its
place's HEAD while the node is its executor's (rework included), the commit delivered from VALIDATING on."""
from __future__ import annotations

import json
import threading
from datetime import datetime
from pathlib import Path

from gfso.adapters.llm.structured import parse_structured, schema_instruction
from gfso.adapters.llm.stats import tag_stage
from gfso.core.graph.model import critiques_key, is_its_executor, signs_as
from gfso.core.types import Stage, register_of
from gfso.validate import read_only_run
from .runner import _blocks

#: each channel a confirmed finding takes as its caller's move (§11.2–11.3, §11.5, §12.10), as a finding's line says it
CHANNELS = {"challenge": "spec defect — CHALLENGE", "block": "missing prerequisite — BLOCK",
            "not-holding": "criterion not met — rework before DELIVER", "split": "split does not add up — re-admit it",
            "none": "no move"}

CRITIQUE_SCHEMA = {
    "type": "object",
    "properties": {"findings": {"type": "array", "items": {
        "type": "object",
        "properties": {"finding": {"type": "string"}, "channel": {"type": "string", "enum": list(CHANNELS)},
                       "probe": {"type": "string"}, "reason": {"type": "string"}},
        "required": ["finding", "channel", "probe"]}}},
    "required": ["findings"],
}

#: one append at a time: two runs ending together each read the list and wrote it back with one of them lost
_RECORDING = threading.Lock()


def brief(engine, task, angle: str = "", seen: dict | None = None) -> str:
    """What the critic reads of `task`, all of it off the graph; `seen`: the tree it is given (`read_only_run`)."""
    chain, t = [], task
    while t is not None:
        chain, t = [*chain, t], engine.graph.get_parent(t.id)
    words = dict.fromkeys(str(w).strip() for n in chain for w in (engine.persons_words(n) or ()) if str(w).strip())
    risks = [n.item for n in register_of(task).items] + [n.item for n in task.spec.accepted_risks]
    deps = [(e, engine.graph.get_task(e.from_id)) for e in engine.graph.declared_edges(task.id)]
    kids, seen = engine.graph.get_active_children(task.id), seen or {}
    return "".join((
        f"# THE NODE: {task.id} — {task.spec.name or task.id}\n{task.spec.description}\n\n",
        "# THE GOALS IT SERVES, ITS PARENT FIRST, UP TO THE ROOT\n",
        "\n".join(f"- {a.id}: {a.spec.name or a.id} — {a.spec.description}" for a in chain[1:]) or "- (it is the root)",
        "\n\n# THE PERSON'S WORDS, AS RECORDED\n", "\n\n".join(words) or "(none recorded over it or above it)",
        "\n\n# ITS CRITERIA, EACH WITH ITS PINNED CHECKS\n", "\n".join(_blocks(task.spec.criteria)) or "- (none)",
        "\n\n# ITS REGISTER (accepted risks; scope exclusions — deliberate absences)\n",
        "\n".join([*(f"- risk: {r}" for r in dict.fromkeys(risks)), *(f"- out of scope: {s}" for s in task.spec.scope)])
        or "- (empty)",
        "\n\n# WHAT IT READS ALONG DEP (each producer, its state, what flows)\n",
        "\n".join(f"- {e.from_id} ({p.state.name if p else 'gone'}: {p.spec.description if p else ''}) — {e.glue}"
                  for e, p in deps) or "- (no declared edge)",
        *(("\n\n# ITS SPLIT\n", "\n".join(f"[{k.id}] {k.state.name}: {k.spec.description}\n" + "\n".join(_blocks(
            k.spec.criteria)) for k in kids)) if kids else ()),
        f"\n\n# ITS TREE\nstate {task.state.name}; ",
        (f"your working directory {seen['copy']} is a copy of commit {seen['commit']} of {seen['place']}, yours to "
         f"build and run in. Open the result and run what it holds: does it hold against the goal?") if "copy" in seen
        else f"no tree to open ({seen['unseen']}): judge the statement" if "unseen" in seen else "",
        f"\n\n# THE ANGLE\n{angle}" if angle else "", "\n\nName the findings, each with its channel.",
    ))


def critique(engine, node_id, llm, angle: str = "", by: str = "") -> dict:
    """One run of the critic over `node_id`, appended to its record (`critiques_key`) and returned: {run, by, role,
    state, tree — {place, tree, commit} it was given to open, None where it opened none (`unseen` says why) —, angle,
    read — whether the model's answer parsed at all: false is no reading, apart from an empty list, which is a finding
    of nothing —, findings [{finding, channel, says, probe, reason?}], model, log_at, at}."""
    task = engine.graph.get_task(node_id)
    system = (Path(__file__).parent / "prompts" / "critique.md").read_text(encoding="utf-8")
    text, seen = read_only_run(engine, str(task.id), llm, system,
                               lambda seen: brief(engine, task, angle, seen) + schema_instruction(CRITIQUE_SCHEMA))
    tag_stage(llm, Stage.CRITIQUE)
    parsed = parse_structured(text or "", CRITIQUE_SCHEMA)
    findings = []
    for f in (parsed or {}).get("findings") or ():
        if isinstance(f, dict):
            c = str(f.get("channel", "")).strip().lower()
            c = c if c in CHANNELS else "none"
            findings.append({"finding": str(f.get("finding", "")), "channel": c,
                             "says": f"{CHANNELS[c]}: {str(f.get('finding', '')).strip()}",
                             "probe": str(f.get("probe", "")),
                             **({"reason": str(f["reason"])} if c in ("challenge", "block") and f.get("reason") else {})})
    run = {"by": str(by), "role": "executor" if is_its_executor(task, by) else
           "issuer" if signs_as(engine.graph.issuer_of(task.id), by) else "other",
           "state": task.state.name, "tree": None if "unseen" in seen else seen, **({"unseen": seen["unseen"]} if
           "unseen" in seen else {}), "angle": angle, "read": parsed is not None, "findings": findings,
           "model": str(getattr(llm, "_model", None) or ""), "log_at": len(engine._audit),
           "at": datetime.now().isoformat(sep=" ", timespec="seconds")}
    with _RECORDING:
        runs = engine.get_critique(critiques_key(task.id)) or []
        run = {"run": len(runs) + 1, **run}
        engine._graph._storage.store_critique(critiques_key(task.id), json.dumps([*runs, run]))
    return run
