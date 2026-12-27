"""Whoever writes a derivation is told, before a refusal, that its command itself exits 0 — in one shared sentence."""
from __future__ import annotations

import re

import pytest

from gfso import issuer, tools_llm
from gfso.core.protocol.procedure import DERIVED_EXITS_0
from gfso.decompose import loop


AUTHORS = pytest.mark.parametrize("said", [
    issuer.MOVE_SCHEMA["properties"]["derivations"]["description"],
    issuer.ISSUER_SCHEMA["properties"]["derivations"]["description"],
    issuer._prompt(),
    loop.AUDIT_SCHEMA["properties"]["derivations"]["description"],
    loop.AUDIT_SCHEMA_PATCH["properties"]["derivations"]["description"],
    tools_llm.TOOLS["revise"].__doc__,
], ids=["a move", "a dispute's answer", "the issuer's prompt", "a plan", "a plan's repair", "an agent's door"])


@AUTHORS
def test_the_sentence_is_said_once(said):
    assert said.count(DERIVED_EXITS_0) == 1 and "<DERIVED_EXITS_0>" not in said


@AUTHORS
def test_no_text_teaches_a_tail_that_masks_a_broken_step(said):
    tails = [x for x in re.findall(r"`([^`]+)`", said) if "||" in x]
    assert tails and all(x.startswith("set -e; ") for x in tails), tails
