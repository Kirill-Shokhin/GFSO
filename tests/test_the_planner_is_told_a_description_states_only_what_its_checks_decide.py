"""The plan's author is told, where it writes checks, the bar its criteria meet before a build: each clause of a description
is one that criterion's checks must fail — else the repair's to pin where the task asks it (`_Agreement._to_pin`), cut where
it does not (`_Agreement._clauses_of`). Told only by the refusal, the
author wrote sentences no check decides and each plan paid a repair round with its re-agreement — measured on the
everyday path (haiku, 2026-12-26): three such sentences in one plan, 8.4 minutes instead of 4.4."""
from gfso.decompose import loop


def test_the_authoring_prompt_says_a_description_states_only_what_its_checks_decide():
    said = " ".join(loop.AUDIT_PROMPT.split())
    assert "the description states ONLY what these checks decide" in said
    assert "It is read clause by clause, each behaviour or condition it names by itself" in said
    assert "is refused before the build where the task asks it: pin a check that fails it" in said
    assert "Where the task does not ask it" in said and "it is cut from the description: leave it unwritten" in said
