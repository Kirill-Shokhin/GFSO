"""A FAIL whose probe asks beyond a criterion's words leaves the executor the canon's two moves, and no text makes him
claim more. The refusal of re-handing the very tree that FAIL validated stands: §12.16 (ii) counts a lift that changes an
artifact a standing verdict indicts as work-keeping, true FAIL or false (§16.9 exc. 1 leaves a false one to the issuer).
The other move is a CHALLENGE that reports what was observed — the criterion, the reading the FAIL applied, the words that
do not state it (§11.2, §11.3: a signal is a report) — never a «spec defect» the executor may believe absent.

CONTROLS: restore any of the old texts (executor.md step 4's «it is a spec defect», packets' «is a spec defect you raise»,
the refusal's «where a criterion asks for what it should not») and the text test goes red; drop `refailed_tree` from
`validation._deliver_rules` and the refusal test goes red. The refusal is its call's answer: no packet repeats it.
"""
from __future__ import annotations

import inspect
from pathlib import Path

from gfso import packets
from gfso.engine import validation
from tests.test_an_unchanged_redelivery_is_no_new_round import (  # noqa: F401 — the refusal stands, pinned here too
    test_the_tree_a_fail_validated_is_refused_re_delivery_at_every_door as test_the_refusal_of_a_validated_tree_stands)

_PROMPT = Path(packets.__file__).parent / "mcp" / "prompts" / "executor.md"
#: what each text must name: the criterion, the reading the FAIL applied, the words that do not state it
_NAMES = ("the reading the FAIL applied",)


def _texts() -> dict:
    step4 = _PROMPT.read_text(encoding="utf-8").split("4. **Blocked?**")[1].split("5. **Deliver.**")[0]
    return {"executor.md step 4": step4,
            "the rework's probe note (packets)": inspect.getsource(packets._why_it_failed),
            "the refusal (validation)": inspect.getsource(validation.refailed_tree)}


def test_every_text_names_the_two_moves_and_claims_no_spec_defect():
    for where, text in _texts().items():
        flat = " ".join(text.replace('"', " ").split())
        assert "spec defect" not in flat, where
        assert "change the result" in flat.lower(), where
        assert "CHALLENGE" in flat or "challenge" in flat, where
        assert any(n in flat or n.replace("FAIL", "fail") in flat for n in _NAMES + ("that reading",)), where
        assert "do not state it" in flat or "does not" in flat or "those words" in flat, where


def test_a_disputed_probe_is_sent_to_no_block():
    """After a refused re-hand a disputed probe is likeliest: BLOCK is only for an output the criterion as written needs,
    never for a probe asking for another node's scope (it invents a Dep edge) — said by the prompt every session reads,
    and the refusal its call answers names no BLOCK."""
    step4 = " ".join(_texts()["executor.md step 4"].split())
    assert "the ids of EVERY node you actually need" in step4
    assert "(a sibling's scope, a requirement no criterion of yours states) is NOT a block" in step4
    assert "BLOCK" not in inspect.getsource(validation.refailed_tree)
