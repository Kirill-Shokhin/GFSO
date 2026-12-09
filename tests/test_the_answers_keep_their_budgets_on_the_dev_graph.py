"""The answers keep their budgets on the shapes of the real development graph, not only on a synthetic one of its size.

A synthetic graph of short names and twelve criteria a part kept every budget while the development graph's own records
passed them (12-10): a node of 79 criteria 3,684 characters against 2,570, one of 29 1,437 against 1,070, a root's
drift 282,649 as raw JSON, a review's findings 4,535 against 2,931, the frontier's flags 1,564 against 1,264. So the
records here are the verbs' answers on that graph, frozen and anonymised word by word (`tests/fixtures/
dev_graph_shapes.json`: long ids, Russian quotes, 79 criteria, a review of long undecided findings, a root's drift, the
engineering stream's frontier with its waits), each rendered in every section it has and held to its form's budget,
the units counted off the record (`docs/door_answers.md`)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from gfso.mcp import text as X
from tests.test_the_answers_keep_their_regulation import _regulation, budget

RECORDS = json.loads((Path(__file__).parent / "fixtures" / "dev_graph_shapes.json").read_text(encoding="utf-8"))
#: each verb's sections read here beside its first read
SECTIONS = {"get_task": ("spec", "criteria", "parts", "deps", "register", "history", "block"),
            "get_review": ("findings",), "claim_drift": (),
            # …but `waiting`: a rule said once over its waits is read off the engine's words (`frontier.Said`), which a
            # frozen record does not keep — its budget is held over a live graph (`test_the_answers_keep_their_regulation`)
            "next_steps": tuple(s for s in X.SECTIONS if s != "waiting")}


def _reads():
    for r in RECORDS:
        for section in ("", *SECTIONS[r["verb"]]):
            yield pytest.param(r, section, id=f"{r['verb']}:{r['args'].get('task_id', r.get('me'))[-40:]}:{section}")


@pytest.mark.parametrize("r, section", list(_reads()))
def test_a_read_of_the_dev_graph_keeps_its_forms_budget(r, section):
    _, forms = _regulation()
    a = X.answer(r["verb"], r["out"], r["args"], section, r.get("me", "engineering"))
    said, row = a.text(), forms[a.form]
    room = budget(row[1], a.units) + a.units.get("say", 0) + len("none") * ("none" in a.fields())
    assert len(said) <= room, f"{len(said)} chars past {a.form!r}'s {room}: {said[:600]}"
    assert not a.fields() - row[2] - {"say", "news", "none"}, a.fields() - row[2]
