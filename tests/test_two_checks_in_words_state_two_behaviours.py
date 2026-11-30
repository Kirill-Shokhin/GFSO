"""A check in words is performed by the observation keyed by its behaviour (`accounting.performed`), so two different
checks in words of one contract stating one behaviour leave no word on which was performed, and neither can pass
(critic over B3). Admission refuses such a contract, naming them; a copy of one check is that check.

CONTROL: drop the `shared_word_behaviours` rung of `admission_defects` — red."""
import gfso.tools as T
from gfso.core.protocol.procedure import admission_defects
from gfso.core.types import Criteria, Probe
from tests.support import make_engine

READ = Probe(behaviour="the README explains the flags", procedure="read the README's flags section")
ALSO = Probe(behaviour="the README explains the flags", procedure="run --help and compare it with the README")


def test_two_checks_in_words_keyed_alike_are_refused_naming_them():
    (said,) = [d for d in admission_defects([Criteria("docs", "documented", check=(READ,)),
                                             Criteria("help", "helpful", check=(ALSO,))]) if "one behaviour" in d]
    assert said.startswith("docs, help:") and "the README explains the flags" in said, said


def test_one_check_restated_is_no_second_check():
    assert not [d for d in admission_defects([Criteria("docs", "documented", check=(READ,)),
                                              Criteria("again", "documented", check=(READ,))]) if "one behaviour" in d]


def test_the_issuers_assign_refuses_it():
    e = make_engine()
    e.start()
    out = T.create_task(e, "n", {"description": "a node", "criteria": [
        {"name": "docs", "description": "documented", "check": [{"behaviour": READ.behaviour, "procedure": READ.procedure}]},
        {"name": "help", "description": "helpful", "check": [{"behaviour": ALSO.behaviour, "procedure": ALSO.procedure}]}]},
        "alice")
    assert "one behaviour" in str(out), out
    e.stop()
