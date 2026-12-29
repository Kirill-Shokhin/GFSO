"""THE one switch every internal LLM role goes through (`llm_factory`), and what a run spent (`session_calls`)."""
from __future__ import annotations

import functools
from contextvars import ContextVar

from gfso.adapters.llm.registry import provider_for
from gfso.adapters.llm.stats import calls_of, tag_stage
from gfso.config import MODEL_DEFAULT


#: what a model made in this context asks before each call it makes, or None: a turn's, whether its place still is the
#: project's (`executions.turn`). Kept by the model: its calls run in threads of their own
ASKED_FIRST: ContextVar = ContextVar("asked_first", default=None)


def _asked_first(llm, ask):
    """`llm`, `ask` called before each call of it."""
    def _held(fn):
        @functools.wraps(fn)
        def _call(*a, **kw):
            ask()
            return fn(*a, **kw)
        return _call
    for name in ("complete", "complete_structured", "run_agent"):
        if (fn := getattr(llm, name, None)) is not None:
            setattr(llm, name, _held(fn))
    return llm


def llm_factory(model: str = MODEL_DEFAULT, execution=None):
    """THE ONE switch every internal gfso LLM role goes through (decompose, validate, critic, execute, contact). `model`
    is a spec `provider/model` (`ollama/qwen3:32b`, `deepseek/deepseek-chat`); an unprefixed id is Anthropic's through
    the Claude Code CLI (`registry.provider_for`). `execution` is WHERE the provider's processes and commands run
    (`ExecutionPort`; this host when None)."""
    llm = provider_for(model, execution)
    return _asked_first(llm, ask) if (ask := ASKED_FIRST.get()) is not None else llm


def session_calls(llm, stage: str) -> list:
    """A run's call records, its last call tagged with the stage that spent it — what every spawned session
    books and hands back as its `stats`, whichever runner made it."""
    tag_stage(llm, stage)
    return list(calls_of(llm))
