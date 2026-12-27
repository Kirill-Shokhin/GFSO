"""A build's files stand in every check of its delivery, and a Python that reads installed packages runs the hooks left
among them — `-I` alone drops the user's packages, not the image's: a judge script that had to print BAD printed OK. Who
writes a check's command, a person's chat agent among them, and the validator who runs its own over the built copy, are
told to start a script on the standard library alone with neither — a form the admission takes."""
import json

import pytest

from gfso.core.protocol.procedure import admission_defects
from gfso.core.types import Criteria, Probe
from gfso.decompose import loop
from gfso.issuer import MOVE_SCHEMA
from gfso.packets import snapshot_note
from gfso.tools_llm import YOURS
from gfso.validate import _VALIDATOR_SCHEMA

ISOLATED = "python3 -I -S {inputs}/judge.py"


@pytest.mark.parametrize("schema", [loop.AUDIT_SCHEMA, MOVE_SCHEMA], ids=["the plan's author", "the issuer"])
def test_who_pins_a_command_is_told(schema):
    assert ISOLATED in json.dumps(schema)


@pytest.mark.parametrize("carried", [True, False])
def test_a_validator_over_a_built_delivery_is_told(carried):
    assert "python3 -I -S" in snapshot_note("/copy", "`make`, which succeeded", carried)


def test_a_persons_chat_agent_is_told_in_the_plan_it_fills():
    assert ISOLATED in YOURS.format(goal='"g"')


def test_no_validator_is_told_to_start_python_plainly():
    assert "plainly" not in json.dumps(_VALIDATOR_SCHEMA)


def test_the_form_told_is_admitted():
    probe = Probe("the judge finds it right", ISOLATED + " && /usr/bin/diff a b", "", inputs=(("judge.py", "print(open('a').read())"),))
    assert not admission_defects([Criteria("c", "the judge finds it right", check=(probe,))])
