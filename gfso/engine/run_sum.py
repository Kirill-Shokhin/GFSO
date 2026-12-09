"""THE RUN'S SUM as the page's deck says it — the money its sessions booked, by kind, and the time its work ran — read
here from the same records the page reads (the ledger, the log, the narration, the processes in flight), by the same
rule (`gfso/web/js/run.js`: `sessions`, `spans`, `rollup`, `clock`; header.js `stalled` for the last moment), so the deck's line needs a few hundred bytes
instead of the whole ledger and narration (976 KB + 1.2 MB, ~3 s on a real project; ui stream, 2026-12-08).

The rule is the page's, ported, not a second one: a session is a ledger row with a node and a duration; a run of an
executor's rounds booked within a second of each other is one chain, drawn end to end from its spawn line; the clock
merges every session and every log entry into stretches no gap of more than GAP splits, and the time worked is their
sum. A change to one side is a change to both — `tests/test_the_usage_summary_sums_as_the_page_does.py` runs run.js
on the records this reads and holds the two equal.
"""
from __future__ import annotations

import functools
import re
from datetime import datetime
from typing import Optional

#: the page's read of the narration (`/api/pipeline?limit=2000`): a chain's spawn line further back is not its
PIPELINE_READ = 2000
#: run.js `GAP`: a stretch with nothing in it longer than this is not the run's time
GAP = 20 * 60e3
_KIND = {"executor": "exec", "consent": "consent", "validate_result": "val", "validator": "val", "issuer": "issuer"}
#: run.js `PROC_KIND`: the processes in flight that are sessions
PROC_KIND = {"delegated_execution": "exec", "delegated_consent": "consent", "validate_result": "val",
             "validate_scope": "val", "issuer_turn": "issuer", "auto_decompose": "plan", "plan": "plan",
             "refine_plan": "plan", "review_decomposition": "plan"}
_SAID = re.compile(r"^([\w.\-]+):\s*(.*)$", re.S | re.A)


@functools.lru_cache(maxsize=1 << 16)
def _at(ts) -> float:
    """A record's moment in ms, as the page's `Date.parse` reads it: a naive stamp is local time, cut to the ms — each
    stamp parsed once: 12k parses were a third of the sum's read."""
    t = ts if isinstance(ts, datetime) else datetime.fromisoformat(str(ts).replace(" ", "T"))
    return round(t.replace(microsecond=t.microsecond // 1000 * 1000).timestamp() * 1e3)


def _add(a, b):
    """A figure a provider may not report: None stays None until something reported adds to it."""
    return a if b is None else (a or 0) + b


def _spawns(pipeline: list) -> dict:
    """{kind: {node: [ms]}} — when each node's executor or validator was spawned, as the narration says."""
    out = {"exec": {}, "val": {}}
    for p in pipeline:
        if not (m := _SAID.match(p["message"])):
            continue
        node, text = m.groups()
        kind = "exec" if re.match(r"executor \S+ spawned", text) else "val" if text.startswith("independent validator") else None
        if kind:
            out[kind].setdefault(node, []).append(_at(p["ts"]))
    return out


def _chains(calls: list) -> list:
    """An executor's rounds booked together (each within a second of the node's next row of that stage) as one chain,
    the chains in the page's order (run.js `spans`)."""
    chain, nxt = {}, {}
    for i in range(len(calls) - 1, -1, -1):
        c = calls[i]
        k = (c["node_id"], c["stage"])
        n = nxt.get(k)
        linked = n is not None and _KIND.get(c["stage"], "plan") == "exec" and _at(calls[n]["ts"]) - _at(c["ts"]) <= 1e3
        chain[i] = [i, *chain[n]] if linked else [i]
        if linked:
            for x in chain[n]:
                chain[x] = chain[i]
        nxt[k] = i
    distinct = list({id(rs): rs for rs in chain.values()}.values())
    return sorted(distinct, key=lambda rs: _at(calls[rs[-1]]["ts"]))


def _spans(calls: list, spawns: dict) -> dict:
    """{call index: (start, end)} — each chain drawn end to end back from its booking, the time since its spawn shared
    out among its rounds (run.js `spans`)."""
    span, prev = {}, {}
    for rs in _chains(calls):
        first = calls[rs[0]]
        e = _at(calls[rs[-1]]["ts"])
        frm = e - sum(calls[i]["duration_ms"] for i in rs)
        val = _KIND.get(first["stage"], "plan") == "val"
        k = (first["node_id"], "val" if val else first["stage"])
        spawn = max((t for t in spawns["val" if val else "exec"].get(first["node_id"], [])
                     if prev.get(k, float("-inf")) <= t <= frm), default=None) if len(rs) > 1 or val else None
        gap = (frm - spawn) / len(rs) if spawn is not None else 0
        for i in reversed(rs):
            d = calls[i]["duration_ms"] + gap
            span[i] = (e - d, e)
            e -= d
        prev[k] = _at(calls[rs[-1]]["ts"])
    return span


def _worked(intervals: list, now: Optional[float]) -> float:
    """The run's time in ms: every interval merged where no more than GAP parts them, the last running to `now` while
    something runs — the page's folded clock's `worked`, which is exactly the merged stretches' sum."""
    merged = []
    for a, b in sorted(intervals, key=lambda x: x[0]):
        if merged and a - merged[-1][1] <= GAP:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    if now is not None and merged:
        merged[-1][1] = max(merged[-1][1], now)
    return sum(b - a for a, b in merged)


def _by_kind(sessions: list) -> dict:
    """{kind: {calls, procs, cost, unpriced, tokens, busy}} — run.js `rollup` over the whole run."""
    out = {}
    for c, kind in sessions:
        o = out.setdefault(kind, {"calls": 0, "procs": 0, "cost": 0.0, "unpriced": 0, "tokens": None, "busy": 0})
        o["calls"] += 0 if c.get("resumed") else 1
        o["procs"] += 1
        o["cost"] += c.get("cost_usd") or 0
        o["unpriced"] += 0 if (c.get("cost_usd") or 0) > 0 else 1
        o["tokens"] = _add(o["tokens"], _tokens(c))
        o["busy"] += c["duration_ms"]
    return {k: {**o, "cost": round(o["cost"], 6)} for k, o in out.items()}


def _tokens(c: dict):
    t = None
    for k in ("input_tokens", "output_tokens", "cache_input_tokens"):
        t = _add(t, c.get(k))
    return t


def run_sum(calls: list, audit: list, pipeline: list, procs: list, now: float) -> dict:
    """{spent, booked, unpriced, by_kind, worked_s, worked_from, last_at} over the records given, as the deck sums them.

    `calls`: the ledger's rows; `audit`: the log's moments (datetimes or stamps); `pipeline`: the narration; `procs`:
    the processes in flight ({verb, task_id, since}); `now`: epoch seconds. `worked_s` is None where no session ran (the
    deck says no run time then); `worked_from` is the epoch second the time worked counts from while something runs —
    a figure that grows by itself — and None when nothing does; `last_at` the epoch second of the latest log entry or
    session end, a session in flight ending now (header.js `stalled`), None before any."""
    calls = [c for c in calls if c.get("ended") != "moved" and (c.get("duration_ms") or 0) > 0 and c.get("node_id")]
    span = _spans(calls, _spawns(pipeline))
    ss = [(c, _KIND.get(c["stage"], "plan")) for c in calls]
    running = [w for w in procs if w["verb"] in PROC_KIND]
    at, ms = [w["since"] * 1e3 for w in running], now * 1e3
    moments = [_at(a) for a in audit]
    last = max([*moments, *(e for _, e in span.values()), *(ms for w in running if w.get("task_id"))], default=0)
    worked = _worked([*span.values(), *((t, ms) for t in at), *((t, t) for t in moments)], ms if running else None)
    ran = bool(ss) or any(w.get("task_id") for w in running)
    return {"spent": round(sum(c.get("cost_usd") or 0 for c, _ in ss), 6), "booked": len(ss),
            "unpriced": sum(1 for c, _ in ss if not (c.get("cost_usd") or 0) > 0), "by_kind": _by_kind(ss),
            "worked_s": round(worked / 1e3, 3) if ran else None,
            "worked_from": round(now - worked / 1e3, 3) if ran and running else None,
            "last_at": round(last / 1e3, 3) if last else None}
