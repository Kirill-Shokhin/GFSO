"""The rules a plan is held to before its build are said to its author before it writes, and to its repair, as they run:
each sentence stands in what the model is given, and its own examples go through the rule it states — so a rule that
moves away from its sentence is red here. Measured over 35 plans of one small request: 16 needed a repair round, two
minutes each, several for a rule told inexactly, wrongly or not at all."""
import copy
import json
from pathlib import Path

import pytest

import gfso.decompose as D
from gfso import issuer
from gfso.core.protocol.procedure import INPUTS_HELD, PIPE_REFUSED, admission_defects
from gfso.core.types import Criteria, Probe
from gfso.critic.runner import criterion_digest
from gfso.decompose import loop as L
from tests.test_a_leaf_stays_a_leaf_through_its_repairs import (ARGUMENT, BY_NUMBER, CRITERIA, NOT_STATED, ONE, PROGRAM,
                                                                REQUEST, SINGLE, Scripted, _built, _crit)

LINE = {"obligation": "The number of files of each extension is printed.", "admits": "prints nothing"}


def _given(call) -> str:
    """All that `call` hands the model: its system text, its message and its schema's descriptions."""
    given = []

    class Model:
        def complete_structured(self, system, user, schema, *a, **k):
            given.append("\n".join((system, user, json.dumps(schema, ensure_ascii=False))))
            return {}
    call(Model())
    return given[0]


def _fold(leaf=True) -> str:
    listed = L._leaf_findings([LINE], []) if leaf else L._owed_findings([LINE])
    return _given(lambda m: L.audit_fold(m, REQUEST, "", listed, leaf=[LINE] if leaf else None))


def _repair() -> str:
    return _given(lambda m: L.audit_fix(m, REQUEST, {"root_criteria": [PROGRAM]}, ["a problem"], leaf=True))


def _refused(command: str, expect: str = "", inputs=()) -> list[str]:
    return admission_defects([Criteria("c", "d", check=(Probe("b", command, expect, inputs=inputs),))])


def test_the_author_is_told_that_asked_is_copied_from_the_task_over_either_list():
    assert _fold().count(L.ASKED_FROM_TASK) == 1 == _fold(leaf=False).count(L.ASKED_FROM_TASK)
    assert "its `asked` copied word for word from the part of # TASK it comes from" in _fold()
    assert "quoting the words it comes from" not in _fold()


@pytest.mark.parametrize("asked, beyond", [
    ("prints how many files of each extension", False),
    ("Make a small utility … how many files of each extension", False),
    ("Prints how many files, of each extension", False),            # …the words are read, not case and punctuation
    (LINE["obligation"], True)])
def test_the_words_of_the_task_pass_as_asked_and_a_readings_line_does_not(asked, beyond):
    assert bool(D.beyond_the_request({"root_criteria": [_crit("c", "d", asked, "x")]}, REQUEST)) is beyond


def test_the_pipe_rule_is_said_by_one_sentence_to_every_author_and_in_its_refusal():
    (said,) = _refused("python exts.py d | tail -1")
    assert PIPE_REFUSED in said and "`| head`" in said and "give the check an `expect`" in said
    for given in (_fold(), _repair(), json.dumps(issuer._CRITERIA, ensure_ascii=False)):
        assert PIPE_REFUSED in given
    doc = " ".join((Path(__file__).parents[1] / "docs" / "PLAN_FORMAT.md").read_text(encoding="utf-8").split())
    rule = PIPE_REFUSED[:PIPE_REFUSED.index(" is refused in such")]
    assert rule.replace("anywhere outside", "anywhere in such a command outside")[len("a"):] in doc
    assert "ends with the program that decides" in doc and "that program last" not in doc


@pytest.mark.parametrize("names, command, refused", [
    ("anywhere", "python exts.py A | python3 judge.py", True),      # …the deciding program as the last stage is no lift
    ("anywhere", "printf g | python exts.py e > $O/s; python3 judge.py $O/s", True),
    ("anywhere", "case $x in a|b) true;; esac", True),
    ("anywhere", "[[ $x =~ a|b ]]", True),
    ("in a subshell", "(python exts.py d | sort)", True),
    ("a `<( … )`", "diff <(python exts.py d | sort) want", True),
    ("a heredoc", "python3 - <<P\nprint(1|2)\nP", True),
    ("unescaped", "grep a\\|b f", False),
    ("quotes", "grep -E 'a|b' f", False),
    ("quotes", 'grep -E "a|b" f', False),
    ("backticks", "test `ls | wc -l` = 3", False),
    ("`$( … )`", "test $(ls | wc -l) = 3", False),
    ("`||` is none", "python exts.py d || exit 1", False),
    ("`set -o pipefail;`", "set -o pipefail; python exts.py d | sort", False),
    ("feed a program by `< file`, write its output to a file, and end with the program that decides",
     "python exts.py d < g > $O/s; python3 judge.py $O/s", False)])
def test_the_pipe_sentence_is_true_of_the_rule(names, command, refused):
    assert names in PIPE_REFUSED
    assert any(PIPE_REFUSED in x for x in _refused(command)) is refused
    assert not any(PIPE_REFUSED in x for x in _refused(command, "1")), "in a check decided by its exit alone"


def test_what_inputs_holds_is_said_to_the_author_and_the_repair():
    assert INPUTS_HELD in _fold() and INPUTS_HELD in _repair()


@pytest.mark.parametrize("names, command, pinned, refused", [
    ("no file of another check", "python3 {inputs}/judge.py", "d/a.txt", True),
    ("not the work", "python3 {inputs}/exts.py d", "d/a.txt", True),
    ("the work, which stands in the working directory", "python3 exts.py {inputs}/d", "d/a.txt", False),
    ("feeds it as `< {inputs}/name`", "python3 exts.py < {inputs}/name", "name", True),
    ("`{inputs}/*` covers `d1/e.py`", "cp -r {inputs}/* w", "d1/e.py", True),
    ("`*` or `?` pattern", "cp {inputs}/d1/?.py w", "d1/e.py", True),
    ("the command names it", "cp {inputs}/d1/a.txt w", "d1/a.txt", False),
    ("the command names it", "python3 exts.py {inputs}/d1", "d1/e.py", False),
    *(("the command names it", f"cp {{inputs}}/d1/e{end} w", f"d1/e{end}", True)
      for end in (".py", ".sh", ".bash", ".c", ".h", ".sql"))])
def test_the_inputs_sentence_is_true_of_the_rules(names, command, pinned, refused):
    assert names in INPUTS_HELD and (not pinned.startswith("d1/e") or f"`{pinned[4:]}`" in INPUTS_HELD)
    assert bool(_refused(command, "1", ((pinned, ""),))) is refused
    if "another" not in names and "not the work" not in names:
        assert not _refused(command, "1", ((pinned, "x"),)), "with any content it is taken"


def test_the_repair_is_told_what_its_patch_does():
    assert L.PATCHED in _repair() and L.PATCHED not in _fold()
    assert "re-emit ONLY the top-level fields you change, complete" not in _repair()


def test_a_patch_does_what_the_repair_is_told():
    a, b, c = (_crit(n, n, "", f"{n}1", f"{n}2") for n in ("first", "second", "third"))
    parts = [{"id": i, "criteria": [a]} for i in ("left", "right")]
    was = {"root_criteria": [a, b, c], "subtasks": parts, "scope": ["x", "y"], "deps": ["kept"]}
    shorter = _crit("first", "first", "", "new")
    now = D._patched(was, {"root_criteria": [shorter], "subtasks": [{"id": "left"}], "scope": ["z"]},
                     "root / criterion second: its check is refused")
    assert now["root_criteria"] == [shorter, c], "replaced whole; left out and named, it leaves; left out, it stays"
    assert now["subtasks"] == [{"id": "left"}, parts[1]] and (now["scope"], now["deps"]) == (["z"], ["kept"])
    assert D._patched(was, {"scope": []}, "root / criterion second")["root_criteria"] == [a, b, c], "no list emitted"


READ_AGAIN = "After any change to it the criterion is read again whole, every clause of its description against its checks"


def test_a_clause_the_task_asks_is_the_repairs_to_pin_and_one_it_does_not_is_cut(monkeypatch):
    asked = Scripted(BY_NUMBER, CRITERIA)
    _built(monkeypatch, asked, (PROGRAM, ARGUMENT))
    assert f"«{ONE}»" in asked.told[0] and READ_AGAIN in asked.told[0]
    unasked = Scripted(NOT_STATED)
    _, spec, _ = _built(monkeypatch, unasked, (PROGRAM, ARGUMENT))
    assert unasked.told == [] and ONE not in spec["root_criteria"][0]["description"]


@pytest.mark.parametrize("change", [{"description": "Other."}, {"check": [{"behaviour": "b", "command": SINGLE}]}])
def test_a_criterion_changed_in_its_words_or_its_checks_is_read_again(change):
    read = lambda c: criterion_digest(D._criterion(c))
    assert read({**PROGRAM, **change}) != read(copy.deepcopy(PROGRAM))


def test_a_repairs_reasons_stand_whole_in_the_record(monkeypatch):
    said = []
    llm = Scripted(BY_NUMBER, CRITERIA)
    _built(monkeypatch, llm, (PROGRAM, ARGUMENT), progress=said.append)
    (line,) = [x for x in said if "repairer: 1 probe(s)" in x]
    reason = llm.told[0].partition("# STRUCTURAL PROBLEMS THE BUILT GRAPH EXPOSED\n- ")[2].partition("\n\nEmit a PATCH")[0]
    assert len(reason) > 140 and line.endswith(reason)
