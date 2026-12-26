"""The plan's author is told, where it writes checks, the bar its criteria meet before a build: a description's every
sentence is a claim one of that criterion's checks must fail (`_Agreement._to_pin`). Told only by the refusal, the
author wrote sentences no check decides and each plan paid a repair round with its re-agreement — measured on the
everyday path (haiku, 2026-12-26): three such sentences in one plan, 8.4 minutes instead of 4.4."""
from gfso.decompose import loop


def test_the_authoring_prompt_says_a_description_states_only_what_its_checks_decide():
    said = " ".join(loop.AUDIT_PROMPT.split())
    assert "the description states ONLY what these checks decide" in said
    assert "a sentence no check of this criterion would fail" in said and "is refused before the build" in said
