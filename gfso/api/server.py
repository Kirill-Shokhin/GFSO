"""FastAPI application — GFSO HTTP API + WebSocket + static UI."""
from __future__ import annotations

import asyncio
import contextvars
import inspect
import json
import os
import re
import sys
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException, Body, Depends, Query
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from starlette.requests import HTTPConnection, Request

from gfso import __version__
from gfso.tools import PARAM_CHOICES, admission_of, graph_read as _graph_read, task_read
from gfso.core.graph.mutations import review_current
from gfso.core.handlers.recommend import suggest_criteria
from gfso.core.handlers.structural import CHECK_TO_FM, FM_LABEL
from gfso.core.types import TaskId, AgentId, State, RETIRED_STATES
from gfso.roster import default_agents
from gfso.runtime import data_dir
from gfso.serverctl import home as _home

# Stamped ONCE, when this process imports its code — not recomputed per request, because the point
# is to report what is LOADED, not what is on disk now. `gfso up` compares the two and restarts on
# a difference, which is how "is the server current" stops being a question anyone has to ask.
from gfso import serverctl as _serverctl
try:
    from gfso.serverctl import source_fingerprint as _sfp
    _CODE_VERSION = _sfp()
except Exception:                                    # never let a diagnostic field break the server
    _CODE_VERSION = "unknown"
from gfso.engine.validation import l2_gate_on as _l2_gate_on, session_fit
from gfso.engine.verdicts import observations
from gfso.tools_llm import mode_staffing
from gfso.validate import validate_internal_on as _validate_internal_on
from gfso.adapters.children import end_this_process, reap as reap_children
from gfso.adapters import resources as _resources
from gfso.adapters.netrecord import said_apart
from gfso import calls, config as _config, past, signin
from gfso.adapters.llm import credentials as _credentials, registry as _providers
from gfso.config import LOOPBACK as _LOOPBACK, DEFAULT_PROJECT
from gfso.engine import Engine
from gfso import tools_llm as _tools
from gfso.tools import held_drafts_review
from gfso.tools import task_out, tasks_read
from gfso.inflight import in_flight, LISTENERS as INFLIGHT_LISTENERS  # the COMPLETE action surface (structural + LLM) — the HTTP mutation surface is generated from it

from .models import (
    CheckResultOut,
    AuditEntryOut, AuditDigestRowOut,
    SuggestCriteriaRequest, SuggestCriteriaResponse, CriteriaIn,
    audit_to_out, audit_digest,
)

WEB_DIR = Path(__file__).parent.parent / "web"

#: How many project names `/api/projects` returns when the caller does not cap it. The whole list is
#: a DOWNLOAD, not an answer: this installation had 354 names plus a `last_active` entry for each —
#: ~19 KB, several thousand tokens — to settle "does my project exist" (measured 2026-09-01). Fifty
#: is twice the shipped picker's own window (`web/index.html` shows 25), so the picker is untouched;
#: `limit=0` lifts the cap for a caller that genuinely wants everything.
PROJECT_PAGE = 50


def _scope_namer(app, req_project):
    """ONE owner for "which project is this request about" — the `?project=` tab scope, or the
    registry's server-wide ACTIVE project when the caller named none.

    It was born inside the money total (`/api/usage`) because a person read $0.54 for a run that had
    spent $7.08 and only found out by passing the parameter. The ACTS have the same hole and it
    costs more there: the fallback is server-wide, so a `next_step` with no project returns a node
    from somebody else's graph and a typo mutates a stranger's. Two answers to "whose graph" would
    be two chances to disagree, so the acts ask this one rather than computing their own."""
    def _scope_name() -> str:
        if app.state.registry:
            return req_project.get() or app.state.registry.active
        return DEFAULT_PROJECT
    return _scope_name


def _naming_the_scope(out, project: str | None):
    """Stamp the project an act answered about onto its own body — including a REFUSAL, which is the
    body a typo produces and therefore the one that needs the scope most. Never overwrites a
    `project` the verb itself said, and says nothing when there is no graph to name."""
    if project and isinstance(out, dict) and "project" not in out:
        return {**out, "project": project}
    return out


def _projects_page(listing: dict, prefix: str, limit: int) -> dict:
    """The project list as an ANSWER rather than a download: the names matching `prefix`, capped at
    `limit`, with `last_active` narrowed to the same page. Nothing is deleted here — those DB files
    are the provenance of past measurements — the door just learned to answer a narrow question
    narrowly. `active` survives both filters: a caller that cannot see where it is standing cannot
    tell a scoped answer from an ambient one. `total` counts what MATCHED, before the cap, so a
    client can still say how many names it did not receive."""
    matched = [n for n in listing["projects"] if n.startswith(prefix)]
    page = matched[:limit] if limit > 0 else matched
    stamps = listing.get("last_active") or {}
    return {**listing, "projects": page, "total": len(matched),
            **({"last_active": {n: stamps[n] for n in page if n in stamps}} if stamps else {})}


def _build_mcp(engine: Engine):
    """MCP server + its streamable-HTTP ASGI app over the SAME Engine instance.
    Returns (mcp, asgi) or (None, None) if the MCP SDK isn't installed (it is a required dependency — reinstall the package)."""
    try:
        # LEFT: the MCP SDK is optional at RUNTIME here — this door serves HTTP with or without it,
        # and the except below is what turns a missing SDK into (None, None) instead of no server.
        from gfso.mcp.server import create_server, http_handler
        mcp = create_server(engine)  # raises RuntimeError if the SDK is absent
    except (RuntimeError, ImportError):
        return None, None
    return mcp, http_handler(mcp)


def _mount_mcp(app, handler) -> None:
    """The agent surface at both spellings of its path, over the SAME Engine the UI's WebSocket observes — `handler`
    answering each at once (`http_handler`); none where the SDK is absent."""
    for path in (signin.MCP_PATH, signin.MCP_PATH + "/") if handler is not None else ():
        app.add_route(path, handler, include_in_schema=False)


def _start_reaper(app, grace: float = 12.0, interval: float = 3.0) -> None:
    """Self-shutdown loop: once ANY lease has existed, zero live leases for `grace` seconds ⟹ the
    last Claude session is gone → exit (the next session's connect.py respawns a fresh server)."""
    def _loop():
        had_any = False
        while True:
            time.sleep(interval)
            now = time.monotonic()
            live = [k for k, ts in list(app.state.leases.items()) if now - ts <= grace]
            for k in list(app.state.leases):
                if k not in live:
                    app.state.leases.pop(k, None)
            if live:
                had_any = True
            elif had_any:
                print("[gfso] last session gone — shutting down", flush=True)
                app.state.exit_fn()
                return
    threading.Thread(target=_loop, daemon=True).start()


def _tool_index() -> dict:
    """The verb registry as an answer, not as knowledge a caller has to already have.

    The door is ONE generated route (`POST /api/run/{tool}`), so an OpenAPI reader sees an untyped
    passthrough and nothing else: a person arriving at this port with curl had to guess every verb
    name and every parameter from error strings, and said so (HTTP door, 2026-09-02). The registry
    already knows all of it.
    """
    out = []
    for name, fn in sorted(_tools.TOOLS.items()):
        params = [p for p in list(inspect.signature(fn).parameters.values())[1:]
                  if not p.name.startswith("_")]
        out.append({"tool": name, "post": f"/api/run/{name}",
                    "required": [p.name for p in params if p.default is inspect.Parameter.empty],
                    "optional": [p.name for p in params if p.default is not inspect.Parameter.empty],
                    "project": name not in _tools.PROJECTLESS_VERBS,
                    "what": ((fn.__doc__ or "").strip().splitlines() or [""])[0][:200],
                    # …AND THE WHOLE CONTRACT, not its first line. The catalogue truncated mid
                    # sentence, so the closed enums a verb takes (`kind`, `reason`) were discoverable
                    # only by being refused — two round trips per verb, where the refusal itself
                    # names the legal values perfectly (HTTP door, 2026-09-02).
                    # …AND THE CLOSED SETS AS DATA. A caller building against this catalogue had to
                    # parse the prose or be refused once per verb to learn them.
                    "choices": {q.name: v for q, v in
                                ((q, PARAM_CHOICES.get(name, {}).get(q.name)) for q in params)
                                if v},
                    "doc": (fn.__doc__ or "").strip()})
    return {"tools": out, "count": len(out),
            "how": "POST /api/run/<tool> with the arguments as a JSON object; `project` rides on "
                   "every verb that is about a graph."}


def _mount_wait(app, _e, _req_project, _scope_name) -> None:
    """A console's transports, apart from the verbs: the one wait on a run (no verb holds a call for it), and its
    witness (`_mount_witness`)."""
    _mount_witness(app, _e, _req_project)
    @app.post("/api/wait")
    def wait(body: dict = Body(default={})):
        """The one wait on a run (`tools_llm.wait_for_the_customer`): answers when the run needs the agent that gave
        the go (`needs_you`), or after `seconds`. A sync route: one worker per waiting customer. `gfso wait` is its
        transport; no MCP verb holds a call for it."""
        body = dict(body or {})
        if (_in_body := body.pop("project", None)):
            _req_project.set(_in_body)
        try:
            e: Engine = _e()
        except KeyError as ex:
            raise HTTPException(404, f"no such project {ex.args[0]!r} — `gfso projects` lists them") from None
        try:
            return _naming_the_scope(_tools.wait_for_the_customer(e, **body), _scope_name())
        except TypeError as ex:
            raise HTTPException(422, str(ex))

    @app.get("/api/steps")
    def held_steps():
        """The frontier as the call's signer reads it, the run's state beside it, marking nothing
        (`tools_llm.held_steps`): what a console's Stop hook reads (`gfso.hold`)."""
        try:
            return _naming_the_scope(_tools.held_steps(_e()), _scope_name())
        except KeyError as ex:
            raise HTTPException(404, f"no such project {ex.args[0]!r} — `gfso projects` lists them") from None


def _mount_witness(app, _e, _req_project) -> None:
    """The console's witness, apart from the verbs: its hook's transport (`gfso.witness`), no agent's move. Its
    predicate reads every project this server holds (`past.OPEN`)."""
    if app.state.registry:
        past.OPEN = app.state.registry.projects
    @app.post("/api/witness")
    def witnessed(body: dict = Body(default={})):
        """A write a console's hook saw in its repository (`past.witness`): {} where a node of the project is at work
        there, else recorded and the line for the agent (`say`). Signed by the call's credential: one that signs
        nothing (`signin.BARE`, the hook of a console whose connection took no name) is recorded with no actor
        (`past.UNSIGNED`), never as the person — a witness moves nothing, and it is what catches work past the system."""
        body = dict(body or {})
        if (_in_body := body.pop("project", None)):
            _req_project.set(_in_body)
        try:
            return past.witness(_e(), str(body.get("repository") or ""), str(body.get("tool") or ""),
                                body.get("paths") or (), str(body.get("key") or ""))
        except KeyError as ex:
            raise HTTPException(404, f"no such project {ex.args[0]!r}") from None


def _mount_acts(app, _e, _req_project, _scope_name) -> None:
    """The ACTS: the whole verb registry over HTTP, and the criteria suggester.

    A read answers about the graph; an act changes it, and they had one body between them.
    This is the door every verb is generated onto — `gfso.tools_llm.TOOLS` — which is why
    it is one mounting rather than a route each."""
    @app.get("/api/tools")
    def list_tools():
        """Every verb this door takes, with its parameters and its first line of documentation."""
        return _tool_index()

    # above; only the action/mutation surface is generated. body = the tool's kwargs as JSON.
    @app.post("/api/run/{tool}")
    def run_tool(tool: str, body: dict = Body(default={})):
        """Run one verb of the registry — `GET /api/tools` names them all — with the JSON body as
        its arguments; that body is the whole authoring surface (create, decompose, signal,
        validate).

        `project` may ride in the body or the query string; without it the scope is the server-wide
        ACTIVE project, and the answer says which graph it was about.

        STATUS CODES, said as they ARE rather than as this sentence used to claim. A call the verb
        could not be given AS WRITTEN — a malformed payload, a value of the wrong shape — is a 422
        carrying the verb's own refusal dict. A call the verb UNDERSTOOD and answered NO to is a
        **200**, with the no in the body (`accepted: false` on `signal`, `recorded: false` on
        `record_verdict`, `refused: true` elsewhere): the engine was asked a question and gave its
        answer, which is a successful call about an unsuccessful act. That is a deliberate position
        and it is defended; what was NOT true is the promise this docstring made, and four testers
        across three waves read the promise, wrote `raise_for_status()`, and were right to call the
        result a contradiction (waves 22–25). 404 is an unknown verb or an absent project, 500 a
        verb that broke.

        The practical rule for a client: branch on the BODY, never on the status. `accepted`,
        `recorded` and `refused` are the fields that carry a refusal, and every verb that can refuse
        sets one of them."""
        # `project` in the BODY as well as the query string — the third spelling of one thing. The
        # CLI takes `project=<name>`, `gfso log` takes `--project`, and this door took it only as a
        # query parameter, so a caller who put it where every other argument goes had it passed to
        # the verb as an unknown keyword and got a TypeError about the verb.
        body = dict(body or {})
        if (_in_body := body.pop("project", None)):
            _req_project.set(_in_body)      # the middleware resets its own token after the request
        fn = _tools.TOOLS.get(tool)
        if fn is None:
            raise HTTPException(404, (
                f"unknown tool '{tool}' — use {_ELSEWHERE[tool]}"
                if tool in _ELSEWHERE else
                f"unknown tool '{tool}'. `GET /api/tools` lists every verb this door takes."))
        _refuse_bad_arguments(tool, fn, body)
        reg = app.state.registry
        signin.narrow(_the_project(reg, app.state.engine, _req_project.get()))     # …as `_engine_for` settles it
        # Only a verb that makes a project makes one, and only for a call some name signs: a read — a roster
        # verb or `canon` included, whoever calls it — names an existing project or is answered 404, and a
        # reader's refused move made and unmade a project first (critic)
        try:
            e, made = _tools.opened_for(tool, lambda create, wake: reg.engine(_req_project.get(), create=create,
                                                                             wake=wake) if reg else app.state.engine)
        except KeyError as ex:
            raise _no_such_project(ex.args[0]) from None
        # WHOSE GRAPH THIS ANSWER IS ABOUT. `project` is optional here and falls back to the
        # server-wide ACTIVE project — deliberate for single-project use, and silent: measured on the
        # human door, a `next_step` with no project handed back a node from another session's graph
        # and a refused call answered about that graph too, with nothing in either body saying whose.
        # A roster verb names none, because it is about no graph (`PROJECTLESS_VERBS`).
        scope = None if tool in _tools.PROJECTLESS_VERBS else _scope_name()
        try:
            out = reg.kept_if_done(made, e, lambda: fn(e, **body)) if reg else fn(e, **body)
            # A REFUSAL KEEPS ITS STATUS AND ITS SHAPE. The verbs answer rather than raise (one
            # wrapper over the registry, `tools.answering`) so that the MCP and CLI doors get
            # structure instead of an exception — but HTTP has a status code for "I understood you
            # and will not do it", and dropping to 200 would have made every refusal look like a
            # success to anything reading the code alone. The BODY is the verb's own dict either way,
            # which is what the caller reads: the old path re-encoded a JSON error message inside a
            # JSON envelope, and a person got quoted braces to unpick.
            # A STATUS CODE AND AN EXIT CODE ANSWER DIFFERENT QUESTIONS, and this door keeps the
            # HTTP one: 4xx is "this call could not be processed as given" (a shape refusal, an
            # unknown key), while an engine that processed the call and answered "no" is a 200 whose
            # BODY carries the answer. The CLI's exit code is about the ACT — `tools.is_refusal` —
            # and the two differing here is correct, not a drift (the typed-records register read it
            # as one; the distinction is the reason this branch tests `refused`, not `error`).
            if isinstance(out, dict) and (out.get("refused") or out.get("unexpected")):
                return JSONResponse(status_code=500 if out.get("unexpected") else 422,
                                    content=json.loads(json.dumps(_naming_the_scope(out, scope),
                                                                  default=str)))
            return _naming_the_scope(out, scope)
        except TypeError as ex:
            # A call that does not fit the verb is answered in the verb's OWN terms. Python says
            # "signal() missing 1 required positional argument: 'source'", which hands a user the
            # interpreter's view of a function they never called and no way to know that `source` is
            # who signs the signal. The door knows the signature; it can say what is missing, what
            # else the verb takes, and stay silent about the implementation. The shape refusals
            # themselves now run BEFORE the engine is resolved (`_refuse_bad_arguments`), so what
            # reaches here is a TypeError from inside the verb rather than from its signature.
            raise HTTPException(422, str(ex))
        except (ValueError, KeyError) as ex:
            raise HTTPException(422, str(ex))

    # === Per-role actions (§11.2) ===

    # === AI Suggest ===

    @app.post("/api/suggest-criteria", response_model=SuggestCriteriaResponse)
    def suggest_criteria_endpoint(req: SuggestCriteriaRequest):
        """Criteria the engine would suggest for a description — it authors nothing in a graph, but it runs a model on
        the person's account, so it is a move: a reader through a front or the LAN would spend it at will (critic)."""
        e: Engine = _e()
        results = suggest_criteria(req.description, e._llm)
        return SuggestCriteriaResponse(
            criteria=[CriteriaIn(name=n, description=d) for n, d in results]
        )

    @app.post("/api/admission")
    def admission_endpoint(spec: dict = Body(...)):
        """What admission would refuse in this contract's criteria, before anyone sends it — the engine's
        own ladder (`admission_defects`, the one every ASSIGN runs), read; a page gating its form on a copy
        of the first two rungs let through a hollow `echo ok` (2026-10-24). Pure: no project, no write."""
        return {"defects": admission_of(spec)}


def _mount_ledgers(app, _e, _req_project, _scope_name) -> None:
    """What the RUN cost and what it did: usage, metrics, the audit and pipeline logs.

    A different read from "what does this node look like" — these are about the run rather
    than the graph, and they share a scope (the project whose money and history is being
    asked about)."""
    @app.get("/api/check_map")
    def get_check_map():
        """The canon's CHECK → failure-mode routing (§9.5) and the FM names (§8.10), served so the
        UI renders the product's table instead of a copy of it — the copy drifted (CHECK-6 shown as
        FM-1 where the canon routes it to no failure mode). Guarded against the canon in
        `tests/test_canon_check_map.py`."""
        return {"check_to_fm": CHECK_TO_FM, "fm_label": FM_LABEL}

    # LEFT while the page reads it: a second door to `usage`, removed once the page reads that one
    @app.get("/api/usage")
    def get_usage(detail: bool = False):
        """What this project's graph COST in model calls: totals, a per-ROLE split (decomposer /
        l2_review / validator / executor), and the calls themselves with `detail=true`.

        `costed_calls` is carried beside `cost_usd` on purpose: a transport that reports no price
        contributes zero, and a money total that cannot tell "free" from "not reported" is the same
        ⊥-as-zero error the metrics refuse elsewhere."""
        # …THE VERB'S OWN ANSWER (ortho audit, D-F16): served by hand, `detail` overwrote the call COUNT with the call
        # rows under one key, and the per-node split and the largest stage never reached this door.
        # WHICH PROJECT THIS IS ABOUT. Without `?project=` the scope falls back to the registry's
        # ACTIVE project — which is server-wide, so it can easily be somebody else's — and the answer
        # was a plausible small number with nothing saying whose. Measured on the human door
        # 2026-08-21: a person read $0.54 for a run that had spent $7.08, and only found out by
        # passing the parameter. A money total has to name its scope.
        return _naming_the_scope(_tools.TOOLS["usage"](_e(), detail=detail), _scope_name())

    # LEFT while the page reads it: a second door to `metrics`, removed once the page reads that one
    @app.get("/api/metrics")
    def get_metrics():
        """The five quality metrics of this project's graph — q_T, q_D, q_V, q_Dep, q_Del — beside
        `false_fail_share`, a diagnostic that is deliberately NOT part of Q (§15.4; high means
        over-strict validation). A null is ⊥: the population was empty, not a score of zero."""
        return _tools.metrics_read(_e())   # the verb's whole answer — a response model dropped what it did not declare

    @app.get("/api/modes")
    def get_modes():
        """Who holds the work in this project now, and for each mode what it needs registered and whether
        it has it — `set_mode`'s own rule (`mode_staffing`), read before anyone asks for a mode, so a page
        offering the choice says what will be refused instead of keeping its own copy of the rule."""
        e = _e()
        return {"current": e.mode(),
                "modes": {m: {p: mode_staffing(e, m, p) for p in ("dispatch", "in_chat")} for m in ("solo", "semi", "auto")}}

    # === Audit ===

    @app.get("/api/audit", response_model=list[AuditEntryOut] | list[AuditDigestRowOut])
    def get_audit(task_id: Optional[str] = None, digest: bool = False):
        """The signal trail, oldest first: what was sent, who signed it, the states it moved between
        — and the attempts the FSM REFUSED, which appear here with `rejected` set and nowhere
        else in a read. `task_id` narrows it to one node; without it, the whole project.
        `digest`: only the rows a page's first frame reads (`audit_digest`), each with `pos`, its place in the whole log
        — the whole log was 6.3 MB on a real project for three facts per node."""
        e: Engine = _e()
        tid = TaskId(task_id) if task_id else None
        if digest:
            return JSONResponse([r for r in audit_digest(e.audit_log()) if tid is None or r["task_id"] == tid])
        return [audit_to_out(a) for a in e.audit_log(tid)]

    @app.get("/api/records_say")
    def get_records_say():
        """What the system's own records say of this project's run (`netrecord.said_apart`), as an agent is told it at the end."""
        return {"said": said_apart(_e().project_name)}

    # === Pipeline observation history (persisted; ticks excluded at the writer) ===

    @app.get("/api/pipeline")
    def get_pipeline(limit: int = _config.PIPELINE_PAGE):
        """What the long verbs said while they ran — decomposition rounds, review, validation —
        persisted, oldest first, the last `limit` entries. Live token ticks are dropped at the
        writer, so this is the durable narrative of a run rather than the WS feed replayed."""
        return _e().pipeline_log(limit)


def _mount_plan_reads(app, _e) -> None:
    """What a page reads about a DECOMPOSITION beside its verbs (`project`, `get_review`, `list_holes`, `get_checks`): the
    plan file before the go."""
    # === L2 critic / validation (POST /api/run/review_decomposition) ===

    # LEFT while the page reads it: a second door to `get_review`, removed once the page reads that one
    @app.get("/api/tasks/{task_id}/critique")
    def get_critique(task_id: str):
        """The Level-2 review of this node's plan as stored: `verified` is whether the plan
        currently carries the gate, `critique` the checker's findings. A null critique means no
        review has run — not a review that found nothing; the two are the same colour to anything
        that reads only the findings. `draft_review`: the review of an act held on the node for it (`get_review`)."""
        e: Engine = _e()
        t = e.graph.get_task(TaskId(task_id))
        if t is None:
            raise HTTPException(404, f"task {task_id} not found")
        return {"verified": review_current(e.graph, t), "critique": e.get_critique(TaskId(task_id)),
                "draft_review": held_drafts_review(e, task_id)}

    @app.get("/api/plan")
    def get_plan():
        """The plan file last written for this project (`plan` / `refine_plan`), as the page shows it before the go:
        its goal, parts, what its review leaves open, what its repair took back, what the go would refuse, its notes;
        `{}` when none was written."""
        return _tools.written_plan((e := _e()).project_name, e)


def _named(tool: str, p) -> str:
    """A parameter as the door should print it — with its CHOICES when the set is closed.

    `revise` takes a `reason`, the hint read "(it also takes reason)", and the field looks like free
    text — so a caller wrote a sentence and was refused by an enum they had no way to know existed
    (HTTP door, wave 26, 2026-09-06). The words are already owned once, in `gfso.tools.PARAM_CHOICES`,
    which this door already imports for its schema; the defect was only that the REFUSAL did not use
    what the schema knows. A second table here would have been the same defect in a new place.
    """
    choices = PARAM_CHOICES.get(tool, {}).get(p.name)
    return f"{p.name}: {'|'.join(choices)}" if choices else p.name

def _refuse_bad_arguments(tool: str, fn, body: dict) -> None:
    """Refuse a call the verb cannot take — BEFORE anything is created for it.

    This check already existed, in the TypeError handler around the call, which meant it ran after
    the engine had been resolved and the project brought into existence. Measured 2026-09-02: a
    malformed `create_task` answered 422 and left the project behind, so a caller getting the payload
    wrong three times accumulated three projects — the same mechanism that had put 315 of them on
    this installation. A check that runs after the side effect is not a guard.
    """
    sig = inspect.signature(fn)
    params = [p for p in list(sig.parameters.values())[1:] if not p.name.startswith("_")]
    required = [p.name for p in params if p.default is inspect.Parameter.empty]
    if missing := [n for n in required if n not in (body or {})]:
        optional = [p.name for p in params if p.default is not inspect.Parameter.empty]
        raise HTTPException(422, f"{tool} needs {', '.join(missing)}"
                                 + (f" (it also takes {', '.join(_named(tool, p) for p in params if p.default is not inspect.Parameter.empty)})"
                                    if optional else ""))
    if unknown := [k for k in (body or {}) if k not in {p.name for p in params}]:
        raise HTTPException(422, f"{tool} does not take {', '.join(unknown)} — it takes "
                                 f"{', '.join(p.name for p in params)}")


def _engine_for(registry, bound: Engine, project: Optional[str], create: bool) -> Engine:
    """Resolve a request's engine: the ?project= scope through the registry, or the single bound one — opened to be
    read, nothing of its run started (`ProjectRegistry.engine(wake=False)`): every route here but the verbs' is a read.

    A read may not author a graph, so an unknown name comes back as a refusal rather than as an
    empty graph under that name — which reads as the caller's own work having vanished.

    The call is settled on that project (`signin.narrow`): a name another console holds there signs nothing in it.
    """
    signin.narrow(_the_project(registry, bound, project))
    if not registry:
        return bound
    try:
        return registry.engine(project, create=create, wake=False)
    except KeyError as unknown:
        raise _no_such_project(unknown.args[0])


#: Verbs that exist on ANOTHER door, and where they are on this one. A bare "unknown tool" for a verb
#: a caller has genuinely seen elsewhere reads as "this product cannot do that" — measured on the HTTP
#: door 2026-09-02, where `delete_project` is on the MCP roster and 404s here, while the capability
#: sits one route away. These verbs are session-scoped by nature (they refuse to delete or switch the
#: ground the CALLER stands on, which needs a session), so they belong to that binding; what is owed
#: is not the verb but the sentence that stops the search. …And the verbs folded into another, for a caller who
#: learned the old name: the effect has one door now, and the refusal names it.
_ELSEWHERE = {
    "next_step": "POST /api/run/next_steps — the whole frontier; its first step is what `next_step` answered",
    "get_dependencies": "POST /api/run/get_graph  {\"deps\": true}",
    "delete_project": "DELETE /api/projects/{name}",
    "use_project": "POST /api/projects/use  {\"name\": \"…\"} — or just pass ?project= per call, "
                   "which is what this door scopes on",
}


def _the_project(registry, bound: Engine, named: Optional[str]) -> str:
    """The project a request's engine resolves to (`_engine_for`): the one it names, else the registry's active, else
    the bound engine's own."""
    return (named or registry.active) if registry else bound.project_name or DEFAULT_PROJECT


def _no_such_project(name: str) -> HTTPException:
    """The refusal for a project this server does not have — named, with where the real list is.

    A read may not author a graph, so a mistyped name has to come back as a refusal rather than as
    an empty graph under that name, which reads as the caller's own work having vanished.
    """
    return HTTPException(
        404, f"no project named '{name}' on this server. A read does not create one — check the "
             f"name against `GET /api/projects`, or author it with a verb that builds a graph "
             f"(`create_task`, `auto_decompose`).")


def _mount_reads(app, _e, _req_project, _scope_name) -> None:
    """Every READ of a graph: nodes, checks, review, holes, metrics, the two ledgers.

    `create_app` answered six different questions in one body of 270 statements — pages,
    reads, acts, projects, lifecycle, events — so its own shape was invisible and a reader
    after one of them walked the other five. Each is its own mounting now; `create_app` is
    the assembly, and the routes it registers are unchanged.
    """

    @app.get("/api/tasks")
    def list_tasks(state: Optional[str] = None, assignee: Optional[str] = None, summary: bool = False):
        """The project's nodes, flat: all of them, or those in one `state` (a State name, e.g.
        `EXECUTING`) or held by one `assignee`. `state` wins when both are given. Summary shape —
        criteria, checks, audit and children come from the per-node read. `summary`: what a page draws the graph by
        (`task_summary`), the rest of a node from its own read."""
        e: Engine = _e()
        if state:
            if state not in State.__members__:
                raise HTTPException(422, (
                    f"'{state}' is a retired state; nodes that were in it are now "
                    f"{RETIRED_STATES[state].name}" if state in RETIRED_STATES else
                    f"no state is called '{state}'")
                    + " — the states are " + ", ".join(State.__members__))
            tasks = e.tasks_by_state(State[state])
        elif assignee:
            tasks = e.tasks_by_assignee(AgentId(assignee))
        else:
            tasks = e.all_tasks()
        # …the summary answered as the JSON it already is, as the graph's read is: the framework's walk of 0.5 MB for a
        # value it could not write was half of this read
        return JSONResponse(tasks_read(e, tasks, True)) if summary else tasks_read(e, tasks)

    @app.get("/api/tasks/{task_id}")
    def get_task(task_id: str):
        """One node with everything that hangs off it: its structural checks, the stored
        recommendation, its full audit trail, its direct children. The read the UI's detail panel
        is built from; an unknown id is a 404, never an empty body."""
        e: Engine = _e()
        with e.one_read():
            return _panel_read(e, task_id)

    # === Unified authoring surface: every gfso tool over HTTP (the SAME gfso.tools.TOOLS that MCP + CLI bind) ===
    # Adding an authoring verb = ONE Engine method + ONE gfso.tools entry → it appears HERE, on MCP, and on the
    # CLI with zero per-adapter edits (no duplicate route to keep in sync). Reads keep their bespoke typed routes
    _mount_acts(app, _e, _req_project, _scope_name)

    # === Metrics ===

    _mount_ledgers(app, _e, _req_project, _scope_name)


    # LEFT while the page reads it: a second door to `available_actions`, removed once the page reads that one
    @app.get("/api/tasks/{task_id}/actions")
    def get_actions(task_id: str, role: Optional[str] = None):
        """Which signals this node admits in the state it is in — narrowed, when `role` is given, to
        the ones that role may send (executor = the node's assignee, issuer = its parent's).
        Empty is an answer, not a gap: a settled node admits nothing. System signals (TIMEOUT)
        are never offered."""
        e: Engine = _e()
        if e.graph.get_task(TaskId(task_id)) is None:
            raise HTTPException(404, f"task {task_id} not found")
        # …THE VERB'S ANSWER, with its reasons: this door filtered the machine's list by a rule of its own (a refusal kept
        # where it was only the caller's role) and said nothing of why a move was missing (ortho audit, D-F1, D-F16).
        # `role` names the party asking; none is every party's view.
        return _tools.TOOLS["available_actions"](e, task_id, role or "*")

    # === Projection (read-only critic input contract) ===

    _mount_plan_reads(app, _e)

    # === Graph ===

    @app.get("/api/graph")
    def get_graph():
        """The graph as the page draws it: the `get_graph` verb's one shaping (`graph_read` — a second one here drifted:
        `label` for the verb's `name`, no `awaiting`, no mode — ortho audit, D-F16), less the frontier, which the page
        reads by `next_steps` (it was 280 of this read's 300 ms), and less what the panel reads off the node's own read
        (`graph_read(drawn=True)`). The verb's whole answer is `POST /api/run/get_graph`. Answered as the JSON it already
        is: the framework's walk of every value for one it could not write was 19 of this read's 45 ms, warm."""
        return JSONResponse(_graph_read(_e(), drawn=True))


def _panel_read(e: Engine, task_id: str) -> dict:
    """One node as the panel draws it."""
    t = e.graph.get_task(TaskId(task_id))
    if t is None:
        raise HTTPException(404, f"task {task_id} not found")
    checks = e.get_checks(TaskId(task_id))
    rec = e.graph._storage.get_recommendation(TaskId(task_id))
    audit = e.audit_log(TaskId(task_id))
    children = e.graph.get_children(TaskId(task_id))
    # the node as the tool door reads it (what blocks it, the findings a ruling names), so the panel and an agent
    # read one node
    return {**task_read(e, task_id),
            "split_after": _split_after(e, TaskId(task_id)),
            "closure": closure_of(e, TaskId(task_id)),
            "checks": [CheckResultOut.of(c).model_dump() for c in checks],
            "recommendation": {"suggestions": list(rec.suggestions)} if rec else None,
            "audit": [audit_to_out(a).model_dump() for a in audit],
            "children": [task_out(c, e, plan=False) for c in children]}


def _mount_pages(app) -> None:
    """The page and its assets — the human door's own surface.

    `create_app` answered six different questions in one body of 270 statements — pages,
    reads, acts, projects, lifecycle, events — so its own shape was invisible and a reader
    after one of them walked the other five. Each is its own mounting now; `create_app` is
    the assembly, and the routes it registers are unchanged.
    """

    @app.get("/")
    async def index():
        """The human door itself: the single page, which drives this same API and watches
        `/ws/events`."""
        return _page_file(WEB_DIR / "index.html")

    @app.get("/tokens.css")
    async def tokens_css():
        """The brand tokens — palette, type scale, fonts — that the UI's stylesheet is written
        against. The single source of truth for colour: `gfso.css` requires this loaded first."""
        return _page_file(WEB_DIR / "tokens.css", "text/css")

    @app.get("/gfso.css")
    async def gfso_css():
        """The UI's own styles, expressed entirely in the tokens above, so recolouring the product
        is an edit to `tokens.css` and never to this."""
        return _page_file(WEB_DIR / "gfso.css", "text/css")

    @app.get("/icon.svg")
    async def icon_svg():
        """The page's icon, served from this origin like every other asset — the door depends on no
        external host."""
        return _page_file(WEB_DIR / "icon.svg", "image/svg+xml")

    @app.get("/js/{name:path}")
    async def page_module(name: str):
        """The page's script modules, one file per unit of the page — served like the stylesheet,
        from disk on every request, so a change shows on reload without a restart; and under js/vendor the third-party
        files it runs on — the graph's libraries, the type faces — so the page draws with no outside host (vendor/
        LICENSES.md; the author, 12-02: «лол что значит без интернета граф не нарисуется»). One door for the page's
        files: «Ендпоинт должны быть чёткие и минимальные по количеству»."""
        # …the name validated as text before the disk is touched: joined and resolved first, `//host/share/x.js` made Windows
        # open a network share — the account's credentials offered, the server frozen ~21 s a request (critic, 12-02)
        m = _PAGE_FILE.fullmatch(name)
        path = WEB_DIR / "js" / name
        if not m or not path.is_file():
            raise HTTPException(404, f"no page module {name!r}")
        return _page_file(path, _VENDOR_TYPES[path.suffix] if m["vendor"] else "text/javascript")


# EVERY PAGE FILE IS REVALIDATED: sent with no Cache-Control, a browser keeps a module by its own heuristic and reloads
# showed an old view — the author saw two colours of FAIL cross in Progress a day after they were made one
# (2026-10-27). `no-cache` makes every reload ask the server; the files are small and read from disk anyway.
class _NotModified:
    """A page file the browser already holds answers 304: `FileResponse` sends an etag and never reads it back, so every
    reload re-downloaded the page over the phone's link."""
    def __init__(self, app): self.app = app
    async def __call__(self, scope, receive, send):
        held = dict(scope.get("headers") or ()).get(b"if-none-match") if scope["type"] == "http" else None
        if not held:
            return await self.app(scope, receive, send)
        same = False
        async def answer(message):
            """The response as it goes out: 304 and no body where the browser's copy is this one."""
            nonlocal same
            if message["type"] == "http.response.start":
                headers = message.get("headers", [])
                same = message["status"] == 200 and dict(headers).get(b"etag") == held
                if same:
                    message = {**message, "status": 304, "headers": [h for h in headers if h[0] != b"content-length"]}
            elif same:
                if message.get("more_body"):
                    return
                message = {"type": "http.response.body", "body": b""}
            await send(message)
        await self.app(scope, receive, answer)


class _Compressed:
    """What the page reads, compressed; the agents' door (`/mcp`, a stream) passes as it was. Level 1: on a loopback
    the bytes cost next to nothing, and over a load's reads level 5 spent 163 ms of CPU where 1 spends 78, for 23% more."""
    def __init__(self, app):
        self.app, self.gzip = app, GZipMiddleware(app, minimum_size=1000, compresslevel=1)
    async def __call__(self, scope, receive, send):
        whole = scope["type"] == "http" and not scope["path"].startswith("/mcp")
        await (self.gzip if whole else self.app)(scope, receive, send)


def _page_file(path, media_type=None):
    return FileResponse(path, media_type=media_type, headers={"Cache-Control": "no-cache"})


def _told_resources(app, loop, q):
    """What an open page is told of each new reading of what the installation holds in Docker: the body
    `GET /api/resources` answers — so it shows it without asking (the author: «интерфейс не должен тригерить новый
    опрос»); while the page is open, the server's reading goes on."""
    def on_resources():
        """The reading as it stands, put on this page's queue from the reading's own thread."""
        reg = app.state.registry
        loop.call_soon_threadsafe(q.put_nowait, {"type": "resources", **_resources.held(reg.names() if reg else None)})
    return on_resources


def _told_list(loop, q, kind: str, field: str):
    """A server-wide list changed — the work in flight: the whole list after it, every
    project's (the page keeps its own and marks the busy ones in its project list). It had polled `/api/runtime` every
    5 s for the first."""
    return lambda now: loop.call_soon_threadsafe(q.put_nowait, {"type": kind, field: now})


def _socket_engine(app, query) -> "Engine | None":
    """The graph a socket watches: none for the list of projects; else the tab's, which rides the url (the middleware
    covers HTTP only) and, like every read, names an EXISTING project: opening a page on a mistyped name created that
    project (2026-10-24)."""
    if query.get("projects"):
        return None
    registry = app.state.registry
    return registry.engine(query.get("project") or None, create=False, wake=False) if registry else app.state.engine


def _mount_events(app) -> None:
    """The live WS feed — every write, pushed to whoever is watching.

    One of the six questions `create_app` used to answer in a single body of 270
    statements; the routes it registers are unchanged.
    """
    # === WebSocket ===

    @app.websocket("/ws/events")
    async def websocket_events(websocket: WebSocket):
        """Live push of every write the engine makes to the graph this socket named (`?project=`,
        the same tab scope the HTTP calls carry — the middleware covers HTTP only, so it is read
        here by hand): `transition` for an accepted signal, `reject` for a refused one,
        `pipeline` for what a running verb reports. The callbacks are unregistered on disconnect,
        so a dropped tab leaves nothing subscribed. Accepted only once subscribed: a page reads what is in flight
        when its socket opens, and a start or end between that and the subscription reached it from neither.
        `?projects=1` is the page with no project, the list of them: no graph is opened for it, and it hears what
        is the whole server's: `inflight`, `resources`, `projects`."""
        try:
            eng = _socket_engine(app, websocket.query_params)
        except (KeyError, ValueError):
            await websocket.accept()
            await websocket.close(code=4404)
            return
        loop = asyncio.get_event_loop()
        app.state.loop = loop
        q: asyncio.Queue = asyncio.Queue()
        app.state.ws_clients.add(q)          # join the global broadcast set (project-list events)

        def on_transition(tid, old, new, sig):
            """An accepted signal as the frame the page redraws from: the node, both states, and
            what moved it."""
            loop.call_soon_threadsafe(q.put_nowait, {
                "type": "transition", "task_id": str(tid),
                "old_state": old.name, "new_state": new.name, "signal": sig.name,
            })

        def on_reject(tid, sig, state):
            """A signal the FSM refused — pushed as an event of its own, because the state that
            refused it is the whole answer to why nothing happened, and a watcher would otherwise
            see only silence."""
            loop.call_soon_threadsafe(q.put_nowait, {
                "type": "reject", "task_id": str(tid),
                "signal": sig.name, "state": state.name,
            })

        def on_info(source, message):
            """What a running verb reports about its own progress, tagged with the stage that said
            it. Not a graph change: nothing here means the graph moved. A plan written is a frame of its own
            (`plan_written`): the page reads the plan again on it (`GET /api/plan`)."""
            loop.call_soon_threadsafe(q.put_nowait, {"type": "plan_written", "msg": message} if source == "plan_written"
                                      else {"type": "pipeline", "source": source, "msg": message})

        server_wide = ((INFLIGHT_LISTENERS, _told_list(loop, q, "inflight", "in_flight")),
                       (_resources.LISTENERS, _told_resources(app, loop, q)))
        if eng is not None:
            eng.on_transition(on_transition)
            eng.on_reject(on_reject)
            eng.on_info(on_info)
        for subs, cb in server_wide:
            subs.append(cb)
        try:
            await websocket.accept()
            await _pushed(websocket, q)
        except WebSocketDisconnect:
            pass
        finally:
            app.state.ws_clients.discard(q)
            for subs, cb in (*server_wide,
                             *(() if eng is None else ((eng._events._on_transition, on_transition),
                                                       (eng._events._on_reject, on_reject),
                                                       (eng._events._on_info, on_info)))):
                if cb in subs:
                    subs.remove(cb)

def _mount_projects(app, _e) -> None:
    """Which graph a caller stands in: list, switch, delete.

    One of the six questions `create_app` used to answer in a single body of 270
    statements; the routes it registers are unchanged.
    """
    # === Projects (multi-project registry; single-project servers report just "default") ===

    @app.get("/api/projects")
    def get_projects(prefix: str = "", limit: int = PROJECT_PAGE):
        """The projects a caller can stand in — filtered, because the full list is a download
        (`_projects_page` carries the measurement and the meaning of `total`)."""
        reg = app.state.registry
        page = _projects_page(reg.list() if reg else
                              {"active": DEFAULT_PROJECT, "projects": [DEFAULT_PROJECT]},
                              prefix, limit)
        # What each listed project is — its goal, where its root stands, when it ran, what it cost —
        # so a person finds a run without opening each one. Only the page's names.
        return {**page, "about": reg.about(page["projects"])} if reg else page

    @app.post("/api/projects/use")
    def use_project(body: dict = Body(...)):
        """Move the SERVER-WIDE active project — the fallback scope of every call that names no
        `?project=`, so this changes what other sessions on this server get too, and a tab that
        passes the parameter is unaffected. Creates the project on first use; answers with the
        registry listing. 400 on a single-project server, 422 on a name the registry refuses."""
        reg = app.state.registry
        if reg is None:
            raise HTTPException(400, "single-project server (no registry)")
        if not (p := signin.within(_config.CALLER.get(), body.get("name"))) or not p.signs_as:
            raise HTTPException(403, f"a move, and this call is signed by no one: {p.lift if p else signin.SIGN_IN}")
        try:
            reg.use(body["name"])
        except (KeyError, ValueError) as ex:
            raise HTTPException(422, str(ex))
        return reg.list()

    @app.delete("/api/projects/{name}")
    def delete_project(name: str):
        """Destroy a project irreversibly: its engine is stopped and its database file removed with
        the whole history in it. Refused for `default` and for the ACTIVE project — switch away
        first; deleting the ground you stand on is the misclick that refusal exists for."""
        reg = app.state.registry
        if reg is None:
            raise HTTPException(400, "single-project server (no registry)")
        try:
            return reg.delete(name)   # refuses default + the active project (switch first)
        except ValueError as ex:
            raise HTTPException(422, str(ex))

def _mount_resources(app) -> None:
    """What this installation holds in Docker: a node's work is stopped by the protocol's verbs, a project's volumes
    removed with the project (`DELETE /api/projects/{name}`) — and an orphan's, by its id, here."""
    @app.get("/api/resources")
    def get_resources():
        """SERVER-WIDE, every project of this installation: its containers per node — role, agent, busy, CPU, memory —
        and its volumes on disk (`resources.held`); `known: false` — volumes no project the registry lists holds. Read
        from Docker alone: no project is woken."""
        reg = app.state.registry
        return _resources.held(reg.names() if reg else None)

    @app.delete("/api/resources/orphans/{project_id}")
    def remove_orphan(project_id: str):
        """Remove the volumes carrying `project_id` (a volume's `project_id` in the reading) where no project the
        registry holds carries it — every record read now — and no container mounts them (`resources.remove_orphan`):
        what was removed, what was refused and why. 409 where it is held, a record does not read or Docker does not
        answer — nothing removed; 404 where no volume carries it."""
        reg = app.state.registry
        if reg is None:
            raise HTTPException(400, "single-project server (no registry)")
        try:
            return _resources.remove_orphan(project_id, reg.ids)
        except LookupError as ex:
            raise HTTPException(404, str(ex))
        except (OSError, ValueError) as ex:
            raise HTTPException(409, f"nothing removed: {ex}")


def _mount_runtime(app, _e, _live_leases, _scope_name) -> None:
    """What THIS process is serving: its roster, a node's verdict, and the runtime panel.

    The panel is the measurement arm's only preflight — code fingerprint, switches, roster
    content — and it belongs with the roster it reports, not with the lease machinery that
    keeps the process alive."""
    # LEFT while the page reads it: a second door to `list_agents`, removed once the page reads that one
    @app.get("/api/agents")
    def get_agents():
        """The delegation roster: the executor roles registered on this server and what each may be
        given. SERVER-WIDE — one file shared by every session and project, which is why the
        answer carries its own `scope` line and why `project=` selects nothing here. Registration
        is a verb, not this read."""
        # …and SAY that `project=` selects nothing here: the roster is one server-wide file, and a
        # caller who passed the parameter every other verb takes got other projects' roles back with
        # no way to tell an ignored argument from a shared registry (measured 2026-08-22).
        return {"agents": default_agents().list(),
                "scope": "server-wide: this roster is shared by every session and project of the "
                         "one server. `project=` selects the GRAPH, never the roster."}

    # LEFT while the page reads it: a second door to `POST /api/verdicts`, removed once the page reads that one
    @app.get("/api/tasks/{task_id}/verdict")
    def get_task_verdict(task_id: str, criterion: str = ""):
        """The stored independent verdict for the node's current delivery, evidence included.

        `record_exec_verdict` persists the per-criterion evidence precisely so the trail shows WHAT
        was verified and not merely the answer (Thm 11) — but nothing could read it back, so a
        contested FAIL was auditable only by reading the server's log. Read-only, and deliberately
        NOT in the agent tool surface: the executor already learns which criteria failed through
        the FAIL signal, and handing it the validator's reasoning would change what a run measures.
        """
        # ONE SHAPE, WHICHEVER DOOR ASKS. This returned the raw record while `get_verdict` — the
        # verb the CLI and the agent door use — answers with state, currency, the delivery it validated
        # and the refused reports beside it. A caller moving between the two crashed on `KeyError:
        # 'state'` (measured on the human door 2026-08-22: "same fact, two schemas").
        e: Engine = _e()
        if e.graph.get_task(TaskId(task_id)) is None:
            raise HTTPException(404, f"task {task_id} not found")
        # …and the scope rides with it, because ONE SHAPE means one shape: the verb's answer over
        # `/api/run` now names the graph it read, and a read door that dropped that would be the
        # same two-schemas defect this endpoint exists to have closed.
        # …AND THIS DOOR IS NOT BOUNDED, because the reader on the other side of it is a PAGE.
        # `get_verdict` shortens long evidence for the agent door, whose client has a cap of its
        # own and got NOTHING when a record passed it. A browser has no such cap, and this panel
        # already had a 300-character cut REMOVED by name — it landed mid-word, with no ellipsis
        # and nothing to click, and evidence is the whole point of the panel. Bounding it here
        # would put that defect back and, worse, tell the reader to run a verb this door does not
        # serve. `criterion=` is accepted for a caller who wants one entry, and changes nothing
        # about the whole read being whole.
        return _whole_verdict(e, task_id, criterion)

    def _whole_verdict(e: Engine, task_id: str, criterion: str = "") -> dict:
        return _naming_the_scope(
            _tools.TOOLS["get_verdict"](e, task_id, criterion=criterion, _trim=False), _scope_name())

    @app.post("/api/verdicts")
    def get_many_verdicts(ids: list[str] = Body(...)):
        """Each named node's verdict, whole (`get_verdict` untrimmed), with its `history` — every verdict recorded on it,
        oldest first, each with its per-criterion values and the delivery it answers: the page's one verdict read. A POST
        because a plan's ids outgrow a request line. A node the graph does not hold is left out."""
        e: Engine = _e()
        with e.one_read():
            return {i: {**_whole_verdict(e, i), "history": observations(e.graph._storage, TaskId(i))}
                    for i in ids if e.graph.get_task(TaskId(i)) is not None}

    def _hash_registry_file() -> str:
        # the stamp `up` compares it with, by the one function that makes it (D-F18: two hand copies)
        return _serverctl.agents_fingerprint(str(_config.agents_path()))

    # Stamped ONCE, at startup, for the same reason `code_version` is: the question is what this
    # PROCESS loaded, not what is on disk now. Read per request it answered with the file's current
    # hash, so the caller compared the file against itself — a comparison that cannot fail, while
    # the defect it was written for (an edited registry that reaches nothing until a restart) went
    # on happening. The roster really is a process singleton, loaded once.
    _AGENTS_VERSION = _hash_registry_file()

    def _agents_fingerprint() -> str:
        """Hash of the agent registry AS LOADED BY THIS PROCESS."""
        return _AGENTS_VERSION

    # ASYNC ON PURPOSE — these two answer the questions everything else is guarded BY, and a sync
    # handler occupies one of the threadpool's limited threads. Every verb route is sync and some of
    # them run for minutes (`auto_decompose`, `validate_result`, a delegated execution), so under a
    # busy graph these queued behind them: measured on a separate app, `/api/runtime` took 14 s
    # against a 3 s client timeout while the lease grace is 12 s. What that unlocked, all at once:
    # `/api/shutdown` stops answering 409 and the server can be stopped with work in flight; the
    # dispatcher stops spawning for a role whose owner's lease has lapsed; and `foreign_holder()`
    # reads a slow answer as "something else is on this port" and a new session gets no tools.
    # Neither handler blocks — one reads process-scoped switches, the other stamps a dict — so they
    # belong on the event loop, where a busy threadpool cannot delay them.
    # === THE ONE DOOR for every provider's credential (`registry.set_credential`) — HTTP and the CLI's `gfso
    # credential`, never MCP: a secret passed through the agent stays in its transcript. Nothing answers with a value.
    @app.get("/api/credentials")
    def get_credentials():
        """Every provider's credentials by name and kind, the one active, the one in force, the order — never a value."""
        return _credentials.listing()

    @app.put("/api/credentials/{provider}")
    def put_credential(provider: str, body: dict = Body(...)):
        """Set `provider`'s credential `name` ({kind?, value, name?}; the kind it takes first and its name by default),
        remove it ({remove: true, name?} — without a name every one), move the pointer ({use: name}) or the order
        ({order: [names]}) — the CLI's `gfso credential` acts; an empty value, an unknown provider or name or a kind it
        does not take is a 422."""
        try:
            if body.get("use") or body.get("order"):
                return (_credentials.use(provider, str(body["use"])) if body.get("use")
                        else _credentials.order(provider, [str(n) for n in body["order"]]))
            value = None if body.get("remove") else str(body.get("value") or "").strip()
            if value == "":
                raise HTTPException(422, "no credential: give `value`, or `remove: true`")
            return _providers.set_credential(provider, body.get("kind") or (_providers.takes(provider) or ("api",))[0],
                                             value, body.get("name"))
        except ValueError as ex:
            raise HTTPException(422, str(ex))

    @app.get("/api/runtime")
    async def get_runtime(project: str = ""):
        """The switches that are PROCESS-scoped, so a client can see what this server actually does — `l2_gate` the
        named `project`'s own where one is named.

        Both change behaviour a caller would otherwise have to infer from silence: with
        `validate_internal` off, a node inside one Del scope self-verifies (§10.3) and no
        independent verdict ever arrives — indistinguishable, from the outside, from a validator
        that is merely slow; with the L2 gate off, execution starts on an unreviewed plan (the
        canon's EXPLORE branch, §9.9). They are set per PROCESS, so a restart can silently drop
        one — which is exactly how a measurement run stalled for 25 minutes waiting on a verdict
        that was never going to come.
        """
        work = in_flight()
        return {"version": __version__,   # the RELEASE; `code_version` below is the source hash
                # WHERE this process keeps state, and WHETHER the agent door is mounted. Both were
                # invisible, and both are ways the live server can differ from the installation
                # asking about it: a second install serves another database, and a hand-started
                # `gfso serve` holds the address with no /mcp — an agent session then 404s while
                # every diagnostic reported a healthy server.
                "home": str(_home()),
                "data_dir": str(data_dir()),
                # Who else is on this server, and is it working. A reconcile that restarts the one
                # server without asking either question ends someone else's run mid-flight: its
                # `claude` children die with it (`gfso.adapters.children`), and their work with them.
                "sessions": len(_live_leases()),
                # SERVER-WIDE, and said so: this counts the long verbs running in THIS process for
                # every session and project, so a reader saw `review_decomposition` beside their own
                # idle graph and read it as theirs (measured 2026-08-21).
                "busy": sorted({w["verb"] for w in work}),
                "busy_note": ("long-running verbs in flight on this server across ALL sessions and "
                              "projects — not necessarily yours"),
                # …and each piece of that work with the project and node it is on, which is what
                # lets a reader count ITS OWN project's work rather than the server's.
                "in_flight": work,
                # …kept empty for the page that still reads it: what is in work is read from the log alone, never from
                # who is connected (the author, 2026-11-18: «никаких консольных и прочих коннектов»)
                "working": [],
                "with_mcp": _config.with_mcp(),
                "autoexit": _config.autoexit(),
                # THE EFFECTIVE VALUES, read from the code that obeys them — not from the
                # environment as this panel happens to see it. This is the measurement arm's only
                # preflight: it refuses to start when `l2_gate` is false, so a declared `true` over a
                # mechanism that is not running would let a run measure stalling instead of
                # acceptance, and nothing would say so. Asking the enforcement point makes the two
                # inseparable by construction.
                "validate_internal": _validate_internal_on(),
                "l2_gate": _l2_gate_on(_e().graph if project else None),
                # …and whether this process may put anything on the person's screen: `up` compares it with the knob the
                # session exports, else a server started without it opens the page at a go the session ran under it
                "no_windows": not _config.windows_allowed(),
                # …and whether this host runs the work the system dispatches (`config.local_agents`): a restart that lost
                # the word stopped every project with no container execution
                "local_agents": _config.local_agents(),
                # …and what a page needs to be the person (`config.page_auth`): `key` once `--protected` declared it
                "page_auth": _config.page_auth(),
                "max_sessions": _config.max_sessions(),
                # …AND WHICH MODEL PLAYS THE SYSTEM'S ROLES: a server started for another model would be reused
                # by a run that asked for this one, and its rows would say a model that did not run
                "system_model": _config.MODEL_DEFAULT,
                # where each agent run's raw stream is kept — empty: not kept (an audit of what the
                # workforce ran needs it, and it is a property of how the server was started)
                "agent_trace_dir": _config.agent_trace_dir(),
                # …AND WHO THIS DOOR'S CALLER IS BY DEFAULT. The page shipped a box reading `pm` — an
                # id registered nowhere — so a person's first Pass/Fail was signed as a stranger and
                # refused, correctly and uselessly (read as a user, 2026-09-02). The identity the
                # frontier computes `mine` against is the one a surface should offer.
                "agent_id": _config.agent_id(),
                # What CODE is actually serving: a running process holds its sources in memory, so an
                # edited tree does not reach it and nothing about the port or the health check says so.
                # Stamped once at startup — comparing it with the tree's is the whole staleness test.
                "code_version": _CODE_VERSION,
                "agents_path": str(_config.agents_path()),
                # …and the CONTENT the process actually loaded. The registry is read once, at
                # startup, so editing the file changes nothing until a restart — and `gfso up`
                # reported "already-correct" while the live server still held the previous
                # validators. The path alone cannot see that; a fingerprint of what was loaded can.
                "agents_version": _agents_fingerprint()}


def _mount_local_agents(app) -> None:
    @app.post("/api/local_agents")
    def set_local_agents(body: dict = Body(...)):
        """The person's word that this host runs the work the system dispatches, unisolated (`config.local_agents`):
        taken from their page alone, as who holds a project's work is — an agent's connection, the CLI and a token
        are the agent's own doors, and the agent runs as the person."""
        if (person := _page_person()) is None:
            raise HTTPException(403, "whether this machine runs agents' work outside Docker is the person's choice, "
                                     "made on their page (the projects list); tell them, and leave it to them")
        if not isinstance(allow := body.get("allow"), bool):
            raise HTTPException(422, "`allow` is true or false")
        _config.set_local_agents(allow, person)
        return {"local_agents": _config.local_agents()}


def _mount_lifecycle(app, _e, engine, _scope_name) -> None:
    """The server's own life: leases, shutdown, the roster and what this process is serving.

    One of the six questions `create_app` used to answer in a single body of 270
    statements; the routes it registers are unchanged.
    """
    _mount_local_agents(app)
    app.state.leases = {}
    app.state.exit_fn = end_this_process


    def _live_leases() -> list[str]:
        """Leases that have heartbeated recently. Expiry belongs HERE, not in the reaper.

        The reaper was the only thing that ever pruned this dict, and it is opt-in now — so a
        session that ended without dropping its lease (a killed client; the drop rides a daemon
        thread) left an entry that never expired. Everything downstream reads `sessions` to decide
        whether a reconcile would interrupt somebody, so one stale entry made every later upgrade
        decline to take effect, permanently and silently.
        """
        now = time.monotonic()
        for k, ts in list(app.state.leases.items()):
            if now - ts > LEASE_GRACE:
                app.state.leases.pop(k, None)
        return list(app.state.leases)
    app.state.live_leases = _live_leases
    # …a name a connection took frees when its bridge's lease lapses (`act_as`) — known only once the server has been up
    # one grace: after a restart every holding survives and no bridge has beaten yet, so each would read lapsed
    up = time.monotonic()
    signin.LIVE_LEASES = lambda: _live_leases() if time.monotonic() - up > LEASE_GRACE else None

    @app.post("/api/lease")
    async def renew_lease(body: dict = Body(...)):
        """Heartbeat one session's claim on this process (`id` in the body), good for about twelve
        seconds. Everything that could interrupt somebody — `/api/shutdown`, the reaper, a
        reconcile — counts these leases, so a client that stops calling is what makes the server
        free to restart."""
        app.state.leases[str(body.get("id", "?"))] = time.monotonic()
        return {"ok": True, "sessions": len(_live_leases())}

    @app.delete("/api/lease/{lease_id}")
    def drop_lease(lease_id: str):
        """Give up a session's claim now instead of waiting out its expiry, so the next reconcile is
        not told the server is busy by a client that has already gone. Unknown ids are `ok`: this
        says the lease is not held, not that it once was."""
        app.state.leases.pop(lease_id, None)
        return {"ok": True, "sessions": len(_live_leases())}

    # A registered executor role may name the lease it belongs to, and then it is only dispatchable
    # while that lease lives. The leases are here; the dispatcher is a layer below and must not
    # import this module, so the answer is handed down as a function. Same expiry as everything else
    # reads — one liveness computation, not a second one that can disagree with the 409 above.
    try:
        default_agents().set_owner_liveness(lambda client: client in _live_leases())
    except Exception:                       # a liveness probe is an improvement, never a boot blocker
        pass

    @app.post("/api/shutdown")
    def shutdown(body: dict = Body(default={})):
        """Stop the server — unless someone is using it, and then only when asked to mean it.

        The rule lives HERE, not in the reconciler, because a client holds its own code in memory:
        an older `gfso up` still on a long-lived session bridge kept restarting a drifted server
        under a run that had paid for hours of work, and no fix in the client could reach it. The
        server is the one party that cannot be out of date about itself.

        `gfso down` and a deliberate restart pass `force`; a routine reconcile does not, and gets
        told who is on it. A newly declared state applies to the NEXT start.
        """
        # ONE definition of "someone is on it": `_live_leases()` also prunes, so a killed client
        # cannot hold the server hostage forever. Two windows here meant two answers to the same
        # question — the endpoint said 90s while everything else said 12.
        live = _live_leases()
        if live and not body.get("force"):
            raise HTTPException(409, f"{len(live)} client(s) are working on this server "
                                     f"({', '.join(sorted(live)[:4])}) — not stopping. Pass "
                                     f"force=true (that is what `gfso down` does) to mean it.")
        threading.Timer(0.3, app.state.exit_fn).start()   # answer first, then exit
        return {"ok": True, "bye": True}

    if _config.autoexit():     # opt-in, see above
        _start_reaper(app)

    # === Delegation roster (read view; registration = the MCP verb) ===

    _mount_runtime(app, _e, _live_leases, _scope_name)


#: The names this door answers to: loopback, the host the one server is configured on, and `config.allowed_hosts()`.
def _door_hosts() -> frozenset:
    """The names the door answers to as its own: the address the server holds, never a loopback name of one it does
    not — `localhost` and `::1` name [::1] too, which another account may bind while this server holds 127.0.0.1 alone,
    and a page it served there read and moved as the person once the browser fell back here."""
    configured = urlparse(_serverctl.BASE).hostname or _LOOPBACK
    return frozenset({_config.bound_address(), configured.lower(), *_config.allowed_hosts()})


def _door_origins() -> tuple:
    """The page's own origins: the one server's port, at each of its loopback names. The port comes from `serverctl`
    (whose single knob is GFSO_SHARED_URL) — a literal 8000 here allowed the page and its API to disagree about which
    server they are. No other port: any account may bind one, and a dev static host's 8080 read every project back."""
    return tuple(f"http://{h if ':' not in h else f'[{h}]'}:{_serverctl.PORT}" for h in sorted(_door_hosts()))


#: the page's files by name alone: a module flat under web/js, or a third-party file under web/js/vendor (its fonts/ beside)
_PAGE_FILE = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*\.js|(?P<vendor>vendor/(?:fonts/)?[A-Za-z0-9_-][A-Za-z0-9_.-]*\.(?:js|css|woff2))")
_VENDOR_TYPES = {".js": "text/javascript", ".css": "text/css", ".woff2": "font/woff2"}

#: What the page may load and do, a second layer under its escaping: what the agents write is shown on it, and a script of
#: theirs running there would hold every verb of a server with no login. `style-src` keeps 'unsafe-inline': the page and its
#: graph library set styles inline, and a style runs nothing.
_PAGE_POLICY = [
    (b"content-security-policy", b"default-src 'self'; script-src 'self'; "
                                 b"style-src 'self' 'unsafe-inline'; font-src 'self'; "
                                 b"img-src 'self' data: blob:; connect-src 'self' ws: wss:; object-src 'none'; base-uri 'none'; "
                                 b"form-action 'self'; frame-ancestors 'none'"),
    (b"x-content-type-options", b"nosniff"),
]


#: the page's shell — what a stranger is served: it holds no data, and says why the rest is refused; and `/signin`, which
#: trades only a code the person minted, so a front run by the system opens a session at its own name
_SHELL = frozenset({"/", "/tokens.css", "/gfso.css", "/icon.svg", "/signin"})


def _the_shell(scope) -> bool:
    return (scope["type"] == "http" and scope.get("method") in ("GET", "HEAD")
            and (scope["path"] in _SHELL or scope["path"].startswith("/js/")))


class _Signed:
    """Every call this door serves runs under the principal its credential resolves to (`signin.principal_of`) — the one
    resolver every door asks — for the whole call: its signer, its default names, its lease, its wait. A stranger
    (`signin.STRANGER`: no credential, from a port forwarder — a container — or, under `--protected`, from anything not the person's own process) is served the page's shell alone: every other read, a
    move and a socket are refused."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket"):
            return await self.app(scope, receive, send)
        p = signin.principal_of(HTTPConnection(scope), signin.link_of(receive))
        if p is signin.STRANGER and not _the_shell(scope):
            if scope["type"] == "websocket":
                return await send({"type": "websocket.close", "code": 4403})
            body = {"refused": True, "error": p.lift, "page_auth": _config.page_auth()}
            return await JSONResponse(body, status_code=403)(scope, receive, send)
        token = _config.CALLER.set(p)
        calls.signed(p.name)
        try:
            return await self.app(scope, receive, send)
        finally:
            _config.CALLER.reset(token)


#: what a call no credential signs may send: the verbs, whose own door tells a read from a move (`tools_llm._signed`),
#: and the routes that write nothing — every other route that is not a GET changes something, and is a move
_OPEN_SENDS = frozenset({"/api/run/{tool}", "/api/admission", "/api/verdicts", "/api/signout"})
#: …and the reads that are not the graph but the person's own setup — which credentials they hold, by name — read
#: only by a call some name signs: what was opened is the graph (critic, 2026-11-16)
_OWN_READS = frozenset({"/api/credentials"})
#: …and what a process of the person's own sends with no credential that signs no name in any graph — a bridge's
#: heartbeat, a stop of the server, a console's wait and its hook's witness, recorded with no actor (`signin.BARE`):
#: the server's life, no move
_CONSOLES_OWN = frozenset({"/api/lease", "/api/lease/{lease_id}", "/api/shutdown", "/api/wait", "/api/witness"})


def _a_move(conn: HTTPConnection) -> None:
    """A route that changes what a party answers for is refused to a call no credential signs (`Principal.lift`) — held
    for the whole app, so a route added later is a move until it is named a read here (critic, 2026-11-16: the guard
    stood on each route by hand, and a new one would have been open to any reader)."""
    method, path = conn.scope.get("method"), conn.scope["route"].path   # a socket has no method: it is served reads
    if (method in (None, "GET", "HEAD", "OPTIONS") and path not in _OWN_READS) or path in _OPEN_SENDS:
        return
    if path in _CONSOLES_OWN and (p := _config.CALLER.get()) is not None and p.via == signin.BARE.via:
        return
    # …and a call that reached a route with no principal is refused too: every HTTP call is served by the door that
    # sets one (`_DoorGuard`), so none here is a route the guard missed, never the system's own call; nor one naming a
    # project another console holds the caller's name in (`signin.within`) — the server's own setup names none
    p, named = _config.CALLER.get(), _names_a_project(conn)
    if named:                       # …a project deleted is checked, never reached
        p = signin.within(p, named, claim=conn.scope["method"] != "DELETE")
    if p is None or not p.signs_as:
        what = "the person's own setup" if path in _OWN_READS else "a move"
        raise HTTPException(403, f"{what}, and this call is signed by no one: {p.lift if p else signin.SIGN_IN}")


def _names_a_project(conn: HTTPConnection) -> Optional[str]:
    """The project a move route acts on by its address: the one it deletes, else its `?project=`; a route settled on the
    active one is narrowed where it opens its engine (`_e`)."""
    deleted = conn.scope["route"].path == "/api/projects/{name}"
    return conn.path_params.get("name") if deleted else conn.query_params.get("project")


def _mount_sign_in(app) -> None:
    """Who the page is: `whoami`, the one-time code `gfso ui` opens it on, and signing out."""
    @app.get("/api/whoami")
    def page_whoami(project: str | None = None):
        """`{name, kind, how, signs_as}` of this call's credential: `name` signs where a move names no one, `signs_as`
        every name it may sign as — the page's "mine" is a view over these, signing nothing; `lift`, for a page about
        `project`, opens that project's page."""
        return signin.whoami(project)

    @app.get("/signin")
    def page_signs_in(request: Request, code: str = "", next_: str = Query("/", alias="next")):
        """Open a page session on a one-time code `gfso ui` wrote, and go to the page; the code is spent."""
        # …back where it was asked from (`gfso ui <project>`): a path of this page only, never another origin
        back = next_ if next_.startswith("/") and not next_.startswith(("//", "/\\")) else "/"
        out = RedirectResponse(back, status_code=303)
        host = (request.url.hostname or "").lower()
        if host in _config.LOOPBACK_NAMES and _config.page_auth() == "local-peer":
            return out          # …the page is the person here as it is: a loopback cookie would reach every port of it
        if (session := signin.redeem(code, host)) is None:
            raise HTTPException(403, "this sign-in code is spent, expired or unknown: run `gfso ui` again")
        secure = request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"
        out.set_cookie(signin.COOKIE, session, httponly=True, samesite="strict", secure=secure)
        return out

    @app.post("/api/signout")
    def page_signs_out(request: Request):
        """End this page's session."""
        signin.sign_out(request.cookies.get(signin.COOKIE) or "")
        out = JSONResponse({"signed_out": True})
        out.delete_cookie(signin.COOKIE)
        return out


class _DoorGuard:
    """Refuses, before any route runs, a request whose Host names someone else, and anything but a read that a browser
    sent from a page not this server's — a socket, or a POST no preflight stops (an empty body stopped the server from
    any page). A client that sends no Origin is not a browser page and passes. The page's own origin is the Host it
    asked, on whatever port the server was started."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket"):
            return await self.app(scope, receive, send)
        headers = dict(scope["headers"])
        host = urlparse("//" + headers.get(b"host", b"").decode("latin-1")).hostname or ""
        origin = headers.get(b"origin", b"").decode("latin-1")
        # …by either scheme: a name of its own served through a TLS proxy in front (`tailscale serve`) is the same page
        # …and the page's own origin is the very one the request asked, scheme, name and port: another loopback name or
        # port is another site — another account's page on 127.0.0.1:8080 or [::1]:<port> opened the person's socket,
        # a browser sending no Sec-Fetch-Site on a socket's handshake (critic)
        own = not origin or origin in (f"{s}://{headers.get(b'host', b'').decode('latin-1')}" for s in ("http", "https"))
        read = scope["type"] == "http" and scope.get("method") in ("GET", "HEAD", "OPTIONS")
        # …and nothing at all a browser marks as sent from another site — an image tag sends no Origin, and a read with
        # `?project=` wakes that project's engine and its clock (`Sec-Fetch-Site`: every current browser, every request)
        foreign = headers.get(b"sec-fetch-site", b"").decode("latin-1") in ("cross-site", "same-site")
        if host in _door_hosts() and not foreign and (read or own):
            async def with_policy(message):
                """`message`, a response's start carrying the page's policy."""
                if message["type"] == "http.response.start":
                    message = {**message, "headers": [*message.get("headers", []), *_PAGE_POLICY]}
                await send(message)
            return await self.app(scope, receive, with_policy if scope["type"] == "http" else send)
        if scope["type"] == "websocket":
            return await send({"type": "websocket.close", "code": 4403})
        await send({"type": "http.response.start", "status": 403,
                    "headers": [(b"content-type", b"text/plain; charset=utf-8")]})
        await send({"type": "http.response.body", "body": b"this door answers only to its own host names and page; "
                                                          b"add a name in GFSO_ALLOWED_HOSTS (SECURITY.md)"})


#: how long a party's door may go quiet and stay alive: a bridge between two heartbeats, a page between its sockets
#: (a reload, a project switch, a reconnect)
LEASE_GRACE = 12.0


def _page_person() -> str | None:
    """The person a page's call is signed in as — a page session's — else None."""
    p = _config.CALLER.get()
    return p.person if p is not None and p.a_page and p.signs_as else None


async def _pushed(websocket, q) -> None:
    """Send what the page is told until it closes — read as it closes, not at the next frame sent to it: a closed tab
    held its queue until a resources tick reached it, up to a minute."""
    async def closed():
        """Until the page closes; then the push ends."""
        while (await websocket.receive())["type"] != "websocket.disconnect":
            pass
        q.put_nowait(None)
    reader = asyncio.ensure_future(closed())
    try:
        while (event := await q.get()) is not None:
            await websocket.send_json(event)
    finally:
        reader.cancel()




async def _expiring(app, every: float = 3.0) -> None:
    """Expire leases on the server's own clock: a console that died unannounced must stop counting as a session (a
    restart's question, `sessions`) though nobody reads `/api/runtime`."""
    while True:
        await asyncio.sleep(every)
        try:
            app.state.live_leases()
        except Exception as e:       # one failed pass must not end expiry for the server's life (critic)
            print(f"gfso: a pass of lease expiry failed ({type(e).__name__}: {e})", file=sys.stderr, flush=True)


def _lifespan(mcp):
    """The app's lifespan: hold the MCP session manager open for as long as the sub-app is mounted
    (the streamable transport needs it running), and end the server's children when it stops.
    uvicorn reaches this shutdown on Ctrl-C, on SIGTERM and in a --reload worker, after its grace
    period; on SIGTERM it then re-raises the default action, which would kill with no reap."""
    @asynccontextmanager
    async def lifespan(_app):
        """Run the app, expiring leases on its own clock and keeping its home's (`runtime.Clocks`: a bounded wait — one an
        earlier server left, one a process beside it wrote — gets its clock with no read and no act), where it serves its
        home; reap the server's children however it stops."""
        beat = asyncio.create_task(_expiring(_app))
        reg = _app.state.registry
        clocks = reg is not None and reg.held.serves and reg.clocks.keeping()
        try:
            if mcp is None:
                yield
            else:
                async with mcp.session_manager.run():
                    yield
        finally:
            beat.cancel()
            if clocks:
                clocks.set()
            reap_children()
    return lifespan


def _split_after(e: Engine, task_id: TaskId) -> Optional[dict]:
    """A split deferred until named parts deliver (FM-6's remedy, §8.6): the engine's own record — the parts it names, its
    reason — and those whose results do not stand yet; the panel says "split after" from it (ON_THE_FLY §5 item 5)."""
    after = (session_fit(e.graph, task_id) or {}).get("after")
    return after and {**after, "waits_on": e.split_waits_on(task_id)}


def create_app(engine: Engine, with_mcp: bool = False, registry=None) -> FastAPI:
    """Assemble the HTTP door: the pages, the reads, the acts, the ledgers, the lifecycle, the events.

    An assembly and nothing else — every route lives in one of the mountings below, so this function
    reads as the list of questions this door answers. `registry` turns on multi-project mode, which is
    the isolation boundary: one port, one server, a graph per project.
    """
    mcp, mcp_asgi = _build_mcp(registry or engine) if with_mcp else (None, None)

    app = FastAPI(title="GFSO", version=__version__, lifespan=_lifespan(mcp), dependencies=[Depends(_a_move)])
    app.state.engine = engine
    app.state.registry = registry
    # one asyncio.Queue per live WS — for GLOBAL broadcasts (project list)
    app.state.ws_clients = set()
    app.state.loop = None
    if registry is not None:
        # A new project is a REGISTRY event, not a per-project transition — so it rides no single WS. Push it
        # to EVERY connected client (event-driven, no poll): each refreshes its project list on receipt.
        def _broadcast_projects(_name=None):
            loop = app.state.loop
            if loop is None:
                return
            for q in list(app.state.ws_clients):
                loop.call_soon_threadsafe(q.put_nowait, {"type": "projects"})
        registry._on_create = _broadcast_projects

    # Per-TAB project view: every request may carry ?project=<name> (the UI appends its tab's project
    # to all /api calls and the WS url) — two browser tabs can watch two projects simultaneously.
    _req_project: contextvars.ContextVar = contextvars.ContextVar("gfso_project", default=None)

    @app.middleware("http")
    async def _project_scope(request, call_next):
        token = _req_project.set(request.query_params.get("project") or None)
        try:
            return await call_next(request)
        finally:
            _req_project.reset(token)

    def _e(create: bool = False) -> Engine:
        """The request-time engine: the ?project= tab scope → the registry's ACTIVE project → the
        single bound engine. A read may not author a graph, so this REFUSES an unknown project by
        default and only the verbs that author pass `create=True`.

        The registry has owned that rule since 315 projects accumulated out of typos, but every read
        on this door called this with the old permissive default, so the rule protected the agent
        door alone. Measured 2026-09-02: `GET /api/graph?project=<typo>` answered 200 with an empty
        graph and left the project behind — which reads, to the person who made the typo, exactly
        like their work having vanished. An unknown project is now a 404 that says so.
        """
        return _engine_for(app.state.registry, app.state.engine, _req_project.get(), create)

    # LOOPBACK ONLY. The shipped UI is served from this same origin, so a wildcard bought nothing —
    # and it cost everything: this server has no authentication (SECURITY.md), and `/api/run/{tool}`
    # exposes the whole tool registry, including a `signal` whose source the caller chooses and a
    # `validate_result` that spawns a model with shell access in a directory the caller names. With
    # `*`, any page the user happened to have open in a browser could drive that chain.
    app.add_middleware(_NotModified)
    app.add_middleware(_Compressed)
    app.add_middleware(CORSMiddleware, allow_origins=list(_door_origins()), allow_methods=["*"], allow_headers=["*"])
    # CORS only governs what a foreign page may READ back; it lets the request through. A page on a name
    # its DNS re-points at 127.0.0.1 is same-origin to the browser and passes CORS untouched, and a
    # socket is outside CORS altogether — so the door itself refuses a Host it does not own, and a browser
    # Origin it does not own on anything but a read (the /mcp door has had this from its SDK).
    # …and outermost, every call's time on this door, `/mcp` included (`calls.Timed`)
    for layer in (_Signed, _DoorGuard, calls.Timed):
        app.add_middleware(layer)

    # === Static UI ===
    _mount_pages(app)
    _mount_sign_in(app)

    # === Task CRUD (create/mutate = /api/run/<tool>; reads stay bespoke) ===
    # ONE owner for "whose graph is this about", built here and handed down: the acts stamp it on
    # their answers, the ledgers scope their totals by it, and two of them would be two chances to
    # disagree about which project a caller is standing in.
    _scope_name = _scope_namer(app, _req_project)
    _mount_reads(app, _e, _req_project, _scope_name)
    _mount_wait(app, _e, _req_project, _scope_name)

    # === Lifecycle: session leases + self-shutdown (the shared-server automation) ===
    # Every connect.py bridge (one per Claude session) heartbeats a lease. Under GFSO_AUTOEXIT=1 the
    # server exits itself once the LAST lease expires — which is now OPT-IN, and used to be what a
    # session-spawned server did. As a product default it was wrong twice over: the UI a person left
    # open kept showing the last graph it had seen, with no indication that the process behind it was
    # gone (the page only retries its socket), and an in-flight delegated executor was orphaned
    # rather than stopped. The server is a background service now: it stays until `gfso down`.
    _mount_lifecycle(app, _e, engine, _scope_name)

    _mount_projects(app, _e)
    _mount_resources(app)

    _mount_events(app)

    _mount_mcp(app, mcp_asgi)

    return app


# Module-level app for `gfso serve` / uvicorn: the SHARED-SERVER entry point — ONE process owns the
# CORE; the human's UI, the WebSocket, and (GFSO_WITH_MCP=1) the MCP agent surface at /mcp all observe
# the SAME engines, so live events (token ticks, active processes) reach every client. This is the
# recommended shape when several agent sessions work in parallel: point their MCP config at
# http://127.0.0.1:8000/mcp instead of spawning a stdio server per session (a second stdio process
# shares the DB file but NOT the event bus — its live ticks are invisible to the UI).
from gfso.runtime import ProjectRegistry as _PR
from gfso.engine.closures import closure_of


def served() -> FastAPI:
    """The server's app over its registry, the active project opened to be read: a process's start is no act on it, so
    a project that stood stays stopped through it (`ProjectRegistry.engine(wake=False)`); its clock is the registry's.
    The demo asked for (`--seed`) is an act, planted on the run it starts."""
    seed = _config.seed_demo()
    # Seeding is OPT-IN here too. Importing this module — which the release smoke test
    # and any introspection tool does — used to build an engine AND write a demo graph.
    registry = _PR(default_storage="memory", default_llm="stub", seed=seed)
    return create_app(registry.engine(wake=seed and registry.active == DEFAULT_PROJECT), with_mcp=_config.with_mcp(),
                      registry=registry)


app = served()
