"""What an author is taught of a check's own files keeps them out of the directory the work reads.

Taught `T=$(mktemp -d); … > $T/out`, a plan pinned seven checks that wrote the tool's output into the very directory the
tool counts: correct work could pass none of them. A log written where the check runs is the same for a tool pointed at `.`.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from gfso import issuer
from gfso.core.protocol import procedure
from gfso.decompose import loop

TOLD = {
    "the pins' schema": str(loop.AUDIT_SCHEMA), "the audit's prompt": loop.AUDIT_PROMPT,
    "the issuer's schema": str(issuer.ISSUER_SCHEMA), "the issuer's prompt": issuer._prompt(),
    "the shared-scratch refusal": procedure.SHARED_SCRATCH,
    "the plan's format": (Path(__file__).parents[1] / "docs" / "PLAN_FORMAT.md").read_text(encoding="utf-8")}
#: …written by design where they stand: what breaks the base, and a derivation, which runs in an empty place of its own.
ELSEWHERE = procedure.MUTATION_TEXT + procedure.DERIVED_EXITS_0


def _redirecting(said: str) -> list[tuple[str, list[str]]]:
    """Each taught example that redirects output, with the files it writes."""
    shown = [x for x in re.findall(r"`([^`\n]+)`", said) if x not in ELSEWHERE]
    return [(x, to) for x in shown if (to := re.findall(r"(?:^|\s)>\s*([^\s;&|)<]+)", x))]


def _beside(example: str, target: str) -> bool:
    """Does `target` lie in a directory the example made, handed to no command as a whole?"""
    made = re.match(r"\$(\w+)/", target)
    return bool(made and f"{made[1]}=$(mktemp -d)" in example and not re.search(rf"\${made[1]}(?![\w/])", example))


@pytest.mark.parametrize("said", [TOLD["the pins' schema"], TOLD["the audit's prompt"]], ids=["schema", "prompt"])
def test_the_example_writes_its_output_beside_the_fixture(said):
    assert any(re.search(r"\$\w+(?![\w/(])", x) for x, _ in _redirecting(said)), _redirecting(said)


@pytest.mark.parametrize("who", TOLD)
def test_no_example_writes_where_the_work_reads(who):
    bad = [x for x, to in _redirecting(TOLD[who]) if not all(_beside(x, t) for t in to)]
    assert not bad, bad


def test_the_examples_are_read():
    assert {w for w in TOLD if _redirecting(TOLD[w])} == {
        "the pins' schema", "the audit's prompt", "the issuer's schema", "the plan's format"}
