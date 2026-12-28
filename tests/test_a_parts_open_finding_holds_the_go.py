"""An obligation of the person's words read into a PART and decided by no check is the split's to secure (§2.4, §8.3, §9.7), so
the go on the plan file waits on it as on the goal's own: named with its part on the draft of the split, answered by the
person or repaired in the plan. It vanished: the root's creation dropped it, a part's, the split's draft was told the root had
read everything, and the split landed `semantic_covered: True` with nothing said.

A refusal names a lift its party can make (§12.16 (ii)): the go's `dispute` answers the go's own words alone, so the answer
names the one that lifts this, by the finding's key.

CONTROLS (each run, each red): the part's findings left out of its entry (`tools_llm._the_files_review`) → every test here;
its entry without the text it was read from → the later round's; the key left out of what is said → the lift's."""
from __future__ import annotations

import json
import re

import pytest

from gfso import tools as T, tools_llm as TL
from gfso.core.types import TaskId
from gfso.critic import runner as R
from tests.test_l2_converges import Reader as Checker, still
from tests.test_the_go_only_adds_to_the_plan import _plan
from tests.test_what_is_read_at_contact_reaches_him import ROOT, _go

PART = {"part": "root.core", "obligation": "[root.core] it reads any encoding", "admits": "a crash on latin-1", "carried": True}
KEY = f"undecided: {PART['obligation']}"


def _held_go(monkeypatch, **kw):
    e, out = _go(monkeypatch, _plan(), {"undecided_obligations": [PART], "semantic_covered": False}, **kw)
    assert out.get("held") and out["open_findings"] == [KEY], out
    assert not e.graph.get_active_children(ROOT), "the split landed over it"
    return e, out


def _lifted(e, out):
    """The lift the answer names, made as it says it."""
    assert KEY in out["say"], out["say"]
    (named,) = re.findall(r"dispute_finding\(task_id=(\S+), criterion='([^']*)', why=<their reason>(, draft=true)?\)", out["say"])
    assert named[1] == KEY
    T.dispute_finding(e, named[0], named[1], "their files are UTF-8, the run shows it", agent="user", draft=bool(named[2]))
    return TL.auto_decompose(e, root_id=out["lifts"]["land"]["root_id"], land=True)


@pytest.mark.parametrize("dispute", ["", "run it as it stands"], ids=["", "the go's own dispute given"])
def test_the_go_waits_on_it_and_names_the_lift_that_works(monkeypatch, dispute):
    e, out = _held_go(monkeypatch, dispute=dispute)
    landed = _lifted(e, out)
    assert not landed.get("error"), landed
    assert [str(k.id) for k in e.graph.get_active_children(ROOT)] == ["root.core", "root.io"]
    rec = e.get_critique(ROOT)
    assert [g["obligation"] for g in rec["undecided_obligations"]] == [PART["obligation"]] and KEY in rec["disputes"]
    e.stop()


def test_beside_the_goals_own_the_goal_waits_for_both(monkeypatch):
    """The goal's own and a part's are one plan's: the goal is issued over neither alone, so never without its split."""
    own = {"obligation": "prints totals", "admits": "none"}
    e, out = _go(monkeypatch, _plan(), {"undecided_obligations": [own, PART], "semantic_covered": False})
    assert out["open_findings"] == ["undecided: prints totals", KEY], out
    T.dispute_finding(e, "root", "undecided: prints totals", "the counts are read one file at a time", agent="user")
    again = TL.auto_decompose(e, root_id="root", land=True)
    assert again["held"] and again["open_findings"] == [KEY] and e.graph.get_task(ROOT) is None, again
    assert not _lifted(e, again).get("error") and len(e.graph.get_active_children(ROOT)) == 2
    e.stop()


def test_a_later_review_reads_it_as_any_part_finding(monkeypatch):
    e, out = _held_go(monkeypatch)
    _lifted(e, out)

    class Split(Checker):
        """…every criterion of the split's node read sufficient."""
        def complete(self, prompt, context=None, **kw):
            return super().complete(prompt, context, **kw) if "Assess EVERY parent criterion" not in prompt else json.dumps(
                {"criteria": [{"criterion": c, "verdict": "sufficient", "why": "read"} for c in ("counts", "errors")], "conflicts": []})
    R.review_decomposition(e, ROOT, llm=Split({"gaps": []}, [still(("1", "unprobed_condition"))]))
    assert e.get_critique(ROOT)["measured"]
    assert KEY in {R.finding_key(g) for g in e.get_critique(ROOT)["undecided_obligations"]}, "its next round lost it"
    e.stop()
