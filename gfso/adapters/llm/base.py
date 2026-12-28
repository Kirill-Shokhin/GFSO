"""What every provider shares, whatever its transport: the call records it keeps and the structured answer it gives.

A provider's own work is ONE method — `_call(system, user)`, a zero-tool answer, appending its call record to `calls`.
The rest is the same for all of them, so it lives once: the stage a call is labelled with, the live-tick hooks, the tools
the last agent run reached for, and the schema-valid answer with its one repair retry (`structured.py` — no transport is
trusted to enforce a schema).
"""
from __future__ import annotations

import logging
import re
import threading
import time

from gfso.adapters.shell import REFUSED, UNREACHED
from gfso.core.types import LLMProviderPort
from . import budget
from .session_record import EXITED, text_of
from .stats import refused_by_limit
from .structured import parse_structured, retry_suffix, schema_instruction, RETRY_SHORTER

log = logging.getLogger(__name__)

#: The keys of one call's record — the neutral shape the ledger stores (`Engine.record_llm_usage`). A provider fills
#: what its transport reports; what it does not report stays None, never 0.
RECORD = ("duration_ms", "input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens",
          "cost_usd", "model", "context_window", "peak_context", "turns", "transport_torn", "ended", "limit_resets_at",
          "resumed", "stop_reason", "error", "at", "credential", "context_budget")


def record(**fields) -> dict:
    """One call's record: every key of `RECORD`, None where the transport said nothing."""
    unknown = set(fields) - set(RECORD) - {"stage", "parse_failed", "place"}
    if unknown:
        raise TypeError(f"not a call record field: {', '.join(sorted(unknown))}")
    # …`at`: when the call ended, stamped as it is booked — the ledger read the drain's moment, one for every round of a
    # run drained together, so a run's rounds and handovers lay on top of each other in time (ui stream, 2026-10-27)
    return {k: fields.get(k) for k in RECORD} | {"at": fields.get("at") or time.time()}         | {k: v for k, v in fields.items() if k not in RECORD}


def _ran_there(result: dict) -> bool:
    """Is a shell call's `result` that of a command that ran? One that exited with an error did. One the CLI refused before
    it started did not, nor one the system refused beside the agent, or whose shell it could not reach."""
    if not result.get("is_error"):
        return True
    said = text_of(result).strip()
    ran = EXITED.match(said) is not None or said.startswith("Command timed out")
    return ran and REFUSED not in said and UNREACHED not in said


class RoundOver(Exception):
    """No process is started for a round the log has already ended (`reports.SessionCalls.over`)."""


class Mine(threading.local):
    """What one thread's call holds: its last record — one provider serves parallel calls (`parallel_safe`), whose
    `calls[-1]` is whichever of them ended last."""
    last = None


class RecordingProvider(LLMProviderPort):
    """A provider that records its calls. Subclasses implement `_call` and, to hold agent roles, `agent_round`."""
    #: the resource's context budget in tokens (`budget.run`), None = its sessions hand over at the ceiling alone
    context_budget: int | None = None
    #: is the run a WORK session — one whose context the system hands over (`budget.run`)? An executor's, set by the
    #: frame that spawns it; a validator's or a consent's run is one round, as before
    budgeted = False
    #: turns per round between two readings of the budget — as finely as the provider can stop a run and continue it
    budget_step = 8
    #: can the provider read its session's context after each tool call from inside the run (`budget.hooked`, `arm`)?
    #: Else the budget reads it between rounds
    handover_hook = False
    #: the work session's own record of its files and commands while a budget runs (`budget._opened`), else None
    session_record = None
    #: what its session may call of the system (`reports.SessionCalls`), set by the frame that spawns it; None for a run
    #: that makes no move
    serves = None
    _mine = Mine()

    def _book(self, rec: dict) -> None:
        """A call's record onto the ledger, with the budget its session ran under: the roster's setting changes later, and
        read back from it a past handover was drawn against a line it never had (ui stream, 2026-10-31)."""
        rec["context_budget"] = self.context_budget if self.budgeted else None
        self._mine.last = rec
        self.calls.append(rec)

    def __init__(self, model: str):
        self._model = model
        self.calls: list[dict] = []       # one `record` per call, in completion order
        self.last_tool_calls: dict[str, int] = {}   # the tools the LAST agent run reached for, by name
        self.last_peak_context = 0
        self.last_shell_ran, self._shell = 0, set()   # how many of its shell calls ran, and their ids
        self.on_tick = None               # optional: live progress lines (`on_tick(msg)`)
        self.stage_hint = ""
        self.resume_fallback = None       # what a lost conversation reopens on, set while a budget runs (`budget.run`)
        self.machine_state = None         # optional: the place's state as the system reads it, for a reopen (`budget.run`)
        self.reads_as_report = None       # optional: does an answer parse as the role's report (`budget._as_note`)
    @property
    def agent(self) -> str | None:
        """Who the calls work as — the name the stage carries (`<node> <role>(<agent>)`), None where it names none: what
        an isolated place shows its session's container as (`ExecutionPort.session`)."""
        return (m := re.search(r"\(([^()]+)\)", self.stage_hint or "")) and m.group(1)

    def begin_run(self) -> None:
        """A new call starts: what the last one reached for and how full it got are its own, not this one's."""
        self.last_tool_calls, self.last_peak_context, self.last_shell_ran, self._shell = {}, 0, 0, set()

    def note_peak(self, tokens: int) -> None:
        """How full the context got on a turn of the call being read — the fullest one is the call's peak."""
        self.last_peak_context = max(self.last_peak_context, tokens or 0)

    def note_tool(self, name: str) -> None:
        """The run reached for a work tool — counted by its name (the invariants read the shell's)."""
        self.last_tool_calls[name] = self.last_tool_calls.get(name, 0) + 1

    def note_tools(self, use: dict | None, results: list, uses: list = (), detail: dict | None = None) -> None:
        """What one event of the run says of its tools: a call it makes (`use`, counted by name), and the results it
        gets back — a shell call's whose command ran is counted (`last_shell_ran`, `_ran_there`); with the message's every
        whole call (`uses`) and the CLI's structured account of a result (`detail`), the session's record (`note_session`)."""
        self.note_session(uses, results, detail)
        if use:
            self.note_tool(str(use["name"]))
            self._shell |= {use.get("id")} if use["name"] == "Bash" else set()
        self.last_shell_ran += sum(1 for r in results if r.get("tool_use_id") in self._shell and _ran_there(r))

    def note_session(self, uses: list, results: list, detail: dict | None = None) -> None:
        """What one event says of the work session's own record (`session_record`), where a budget keeps one."""
        if self.session_record is not None:
            for u in uses:
                self.session_record.use(u)
            for r in results:
                self.session_record.result(r, detail if len(results) == 1 else None)

    def tag_last(self, stage: str) -> None:
        """Label the most recent call with its pipeline stage (the caller knows; the port does not)."""
        if self.calls:
            self.calls[-1]["stage"] = stage

    def _call(self, system: str, user: str) -> str:
        raise NotImplementedError

    def run_agent(self, system: str, user: str, allowed_tools: tuple[str, ...], cwd: str | None = None,
                  timeout: int | None = None, max_turns: int | None = None, session: str | None = None) -> str:
        """The port's agent run — a work session's under its ceiling and the resource's budget (`budget.run`), whose
        rounds continue by the budget's own rule; any other's one round (`LLMProviderPort`)."""
        if not self.budgeted:
            return self.agent_round(system, user, allowed_tools, cwd, timeout, max_turns, session)
        return (budget.hooked if self.handover_hook else budget.run)(self, system, user, allowed_tools, cwd, timeout,
                                                                     max_turns, session)

    def agent_round(self, system, user, allowed_tools, cwd, timeout, max_turns, session) -> str:
        """One round of an agent run, the transport's own."""
        return LLMProviderPort.run_agent(self, system, user, allowed_tools, cwd, timeout, max_turns, session)

    def arm(self, sid: str, state: dict, cwd: str | None = None) -> None:
        """The handover hook armed for the conversation `sid` where its session will run (`cwd`), with the state it
        reads (`handover_hook`)."""
        raise NotImplementedError

    def window(self) -> int | None:
        """The model's context window as last reported, None before any call reported one."""
        return None

    def close_session(self, system: str, prompt: str, allowed_tools, cwd, timeout, session) -> str:
        """The session's last answer — what it hands the next one (`budget.CLOSE`), its conversation continued under
        the same tools so its cached prefix holds."""
        return self.agent_round(system, prompt, allowed_tools, cwd, timeout, budget.CLOSE_TURNS, session)

    def complete(self, prompt: str, context: str = "") -> str:
        return self._call(context or "You are a GFSO System LLM analyzing task decompositions.", prompt)

    def complete_structured(self, system: str, user: str, schema: dict) -> dict:
        """The port's structured contract: a dict satisfying `schema`'s required keys, {} on failure."""
        self._mine.last = None
        text = self._call(system, user + schema_instruction(schema))
        parsed = parse_structured(text, schema)
        if parsed is not None:
            return parsed
        own = self._mine.last
        if refused_by_limit([own]):
            return {}                          # nothing ran: no reply to have failed parsing, nothing to retry
        if own:
            own["parse_failed"] = True  # keep the wasted attempt visible in stats
        if text:  # one repair retry with the failure fed back
            cut = bool(own) and own.get("stop_reason") == "max_tokens"
            parsed = parse_structured(self._call(system, user + schema_instruction(schema)
                                                 + (RETRY_SHORTER if cut else retry_suffix(text, schema))), schema)
            if parsed is not None:
                return parsed
        log.warning(f"{type(self).__name__} structured call: no schema-valid json after retry")
        return {}
