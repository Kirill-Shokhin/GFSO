"""Three doors, in one wave, were told to wait for a validator that could never run.

`validated_by_instrument` answers "will an instrument validate this delivery without being asked", and the
reply a DELIVER carries is built on it: *"an independent validator is bound to this node and validates
this delivery by itself — wait for it … Recording your own verdict here would race it."*

It was asking a different question: is ANY validator on the roster. The roster is one server-wide
file, so a project that had registered nothing inherited the answer from twenty-five roles belonging
to seventeen other projects. Wave 26 (2026-09-06) reported it from the HTTP door and from a fresh
install independently, both as their worst moment: the user waits forever for a validator that will never
come, and the same sentence warns them off `validate_result`, which is the thing that would have
worked. The reply's own `next` field said the opposite in the same object.

The scope rule already existed one layer over, in `validator_for`: this project's roles, then UNSCOPED
ones (shared by design), never another project's. The DELIVER reply's promise itself left the answer with the
regulation of the door's answers (`docs/door_answers.md`): what stands here is the roster's own reading of it.
"""
from __future__ import annotations

import pytest

from tests.support import make_engine, REGISTER

_RISK = REGISTER


@pytest.fixture(autouse=True)
def _no_plan_gate(monkeypatch):
    monkeypatch.setenv("GFSO_L2_GATE", "0")


def test_nothing_published_yet_falls_back_to_what_is_known():
    """A graph nobody has dispatched over has an empty map, which is ⊥ about ownership rather than a
    statement that no instrument exists — so the older, coarser answer stands there."""
    e = make_engine()
    e.start()
    e.project_name = "mine"
    e._graph.authorized_validators = {"val-1"}
    assert e.workforce.has_an_instrument() is True
    e.workforce.publish_validator_projects({"val-1": "somebody-else"})
    assert e.workforce.has_an_instrument() is False
    e.stop()
