"""A file pinned beside a check reaches that check byte for byte as its author's answer gave it: through the reading of
the answer, the build, the plan file, its reading back at the go, and the laying for a run. A live plan's JSON samples
stood with their quotes escaped twice (2026-12-29); this holds the product's side of that way, whose steps change
nothing: a file meant to hold backslashes keeps them, and none is unescaped by guess.

CONTROL: write the plan file's strings with a second escaping, or lay the files in text mode → red."""
import json

import pytest

from gfso.adapters.llm.base import RecordingProvider
from gfso.core.protocol.procedure import materialize_inputs
from gfso.core.types import HOST, TaskId
from gfso.decompose import artifact, planning
from gfso.decompose.build import build_graph_live
from gfso.decompose.extract import extract_spec
from gfso.decompose.loop import AUDIT_SCHEMA
from tests.engines import _engine

SAMPLES = {
    "one_line.json": '[{"name": "Анна, \\"А\\"", "note": "two\\nlines", "path": "C:\\\\x"}]',
    "lines.json": '{\n  "a": "say \\"hi\\"",\n  "u": "\\u0041"\n}\n',
    "escaped.txt": '{\\"a\\": 1}',                   # the backslashes ARE its content: kept, not guessed away
    "quotes.txt": "'''\"\"\"\n'it''s'",
    "leading.txt": "\n\n\\",
    "crlf.csv": 'a,v\r\nx,"1,000"\r\n',
    "bare_cr.txt": "a\rb\n\ttab \x01\x7f\n",
    "wide.txt": "ёж 😀 \u2028 \ufeff\n",
    "no_newline.txt": "a\nb",
    "empty.txt": "",
}


class _Answers(RecordingProvider):
    """A provider whose one answer is `text`, read as every structured answer is."""

    def __init__(self, text: str):
        super().__init__("m")
        self._text = text

    def _call(self, system: str, user: str) -> str:
        return self._text


def _answer(ensure_ascii: bool) -> str:
    """The author's answer in the schema's own shape: each file a {path, content}."""
    check = {"behaviour": "reads its samples", "command": "python tool.py {inputs}", "expect": "ok",
             "inputs": [{"path": n, "content": b} for n, b in SAMPLES.items()]}
    plan = {"name": "tool", "root_criteria": [{"name": "reads", "description": "it reads them", "check": [check]}],
            "subtasks": [], "mappings": [], "deps": [], "accepted_risks": [], "scope": []}
    return f"The plan:\n```json\n{json.dumps(plan, ensure_ascii=ensure_ascii)}\n```\n"


def _built(spec: dict):
    e = _engine()
    _, root, dropped = build_graph_live(spec, "Build tool.py", e)
    assert not dropped
    return e, root


@pytest.fixture(params=[True, False], ids=["ascii", "utf8"])
def laid(request, tmp_path, monkeypatch) -> dict:
    """{file: its bytes where a check of the plan reads it}, from the author's answer on."""
    monkeypatch.setattr(planning, "data_dir", lambda: tmp_path / "state")
    spec = _Answers(_answer(request.param)).complete_structured("s", "u", {**AUDIT_SCHEMA, "required": ["root_criteria"]})
    e, root = _built(spec)
    path = planning.kept(artifact.render("Build tool.py", extract_spec(e, str(root))))
    e, root = _built(artifact.parse(planning.text_of(str(path)))["spec"])               # the go builds from the file
    (d,) = materialize_inputs(e.graph.get_task(TaskId(str(root))).spec.criteria, tmp_path / "run", HOST).values()
    return {n: (d / n).read_bytes() for n in SAMPLES}


def test_a_pinned_file_is_read_byte_for_byte_as_its_author_gave_it(laid):
    assert laid == {n: b.encode("utf-8") for n, b in SAMPLES.items()}


def test_a_pinned_json_file_valid_as_authored_is_valid_as_the_check_reads_it(laid):
    for n in ("one_line.json", "lines.json"):
        assert json.loads(laid[n]) == json.loads(SAMPLES[n])
