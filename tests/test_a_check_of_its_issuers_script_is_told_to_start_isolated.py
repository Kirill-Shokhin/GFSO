"""A build's files stand in every check of its delivery, and a Python started without `-I` runs the hooks left for it: a
judge script that had to print BAD printed OK. Who writes a check's command, and the validator who runs its own over the
built copy, are told to start such a script isolated — a form the admission takes."""
import json

import pytest

from gfso.core.protocol.procedure import admission_defects
from gfso.core.types import Criteria, Probe
from gfso.decompose import loop
from gfso.issuer import MOVE_SCHEMA
from gfso.packets import snapshot_note

ISOLATED = "python3 -I {inputs}/judge.py"


@pytest.mark.parametrize("schema", [loop.AUDIT_SCHEMA, MOVE_SCHEMA], ids=["the plan's author", "the issuer"])
def test_who_pins_a_command_is_told(schema):
    assert ISOLATED in json.dumps(schema)


@pytest.mark.parametrize("carried", [True, False])
def test_a_validator_over_a_built_delivery_is_told(carried):
    assert "python3 -I" in snapshot_note("/copy", "`make`, which succeeded", carried)


def test_the_form_told_is_admitted():
    probe = Probe("the judge finds it right", ISOLATED + " && /usr/bin/diff a b", "", inputs=(("judge.py", "print(open('a').read())"),))
    assert not admission_defects([Criteria("c", "the judge finds it right", check=(probe,))])
