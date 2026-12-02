"""Where the person checks a whole himself and a DONE part's pinned check did not hold on the whole's tree, the page lets him
say so (`failing` beside `ran`); his PASS stands and carries the split's denial to its decomposer (§11.2 PASS, §11.4), and
the whole's panel says which parts his PASS passed over (`split_denied`). Decided on the record: the engine's own seam
(tests/test_a_persons_pass_over_a_failing_part_stands.py), the page's functions under node, the verdict read back."""
import json

import pytest

import gfso.tools as T
from gfso.core.protocol.procedure import probe_id
from gfso.core.types import TaskId
from gfso.signin import PAGE
from tests.support import make_engine
from tests.test_a_check_in_words import READ
from tests.test_a_persons_pass_over_a_failing_part_stands import PART, SEAM, _delivered, _home, _pid  # noqa: F401
from tests.test_a_seam_he_issues_is_checked_by_the_validator import _as
from tests.test_the_pages_moves_as_the_canon_has_them import HERE, call, run


def checks_of(e, own):
    """The criterion's checks as the form lists them: its own pin, then the DONE part's (`part_probes`)."""
    return [[{"id": own, "what": "own"}, {"id": _pid(e), "what": "the part's", "part": "pc"}]]


def test_his_pass_over_a_part_he_saw_failing_carries_the_splits_denial(tmp_path):
    e = _delivered(tmp_path)
    own = T.get_task(e, SEAM)["criteria"][0]["probe_ids"][0]
    said = {"notes": ["cat works; the stub's check printed cat's banner, not stub"], "checks": {"0": "held", "1": "failed"}}
    out = call(tmp_path, "acts.js", "verdictOf", ["d"], checks_of(e, own), said, True)
    assert out == {"observed": {"d": {"note": said["notes"][0], "ran": [own, _pid(e)], "failing": [_pid(e)], "held": [own]}},
                   "failed": [], "open": [], "verdict": "PASS"}
    rec = T.record_verdict(e, SEAM, "PASS", reviewer="user", observed=out["observed"])
    assert rec.get("recorded") is not False, rec
    vr = T.get_verdict(e, SEAM)
    assert vr["verdict"] == "PASS" and vr["split_denied"] == {"d": [PART]}
    shown = run_panel(tmp_path, vr)
    assert len(shown) == 1 and "the split&#39;s denial, to its decomposer" in shown[0] and "on d" in shown[0]


def test_a_part_check_he_did_not_run_leaves_a_pass_open_and_the_engine_would_refuse_it(tmp_path):
    e = _delivered(tmp_path)
    own = T.get_task(e, SEAM)["criteria"][0]["probe_ids"][0]
    out = call(tmp_path, "acts.js", "verdictOf", ["d"], checks_of(e, own), {"notes": ["n"], "checks": {"0": "held", "1": "no"}}, True)
    assert out["verdict"] is None and out["open"] == ["d"]
    rec = T.record_verdict(e, SEAM, "PASS", reviewer="user", observed=out["observed"])
    assert rec.get("recorded") is False or T.get_verdict(e, SEAM)["verdict"] != "PASS", rec   # …what the form would not send


# d: two own checks and a part's; e: one own check and the SAME part's check; f: no check of its own
CHECKS = [[{"id": "x", "what": "own"}, {"id": "y", "what": "own 2"}, {"id": "p", "what": "part", "part": "pc"}],
          [{"id": "z", "what": "own 3"}, {"id": "p", "what": "part", "part": "pc"}], []]
CRITS = ["d", "e", "f"]


def test_a_failed_check_sends_a_fail_at_once_claiming_nothing_unrun(tmp_path):
    """FALSE AND anything is FALSE (§2.3): the first check that did not hold decides its criterion and the verdict; the checks
    he did not run are not asked for it and not claimed run (critic: the form made him invent answers before a FAIL)."""
    out = call(tmp_path, "acts.js", "verdictOf", CRITS, CHECKS, {"notes": ["x broke", "", ""], "checks": {"0": "failed"}})
    assert out == {"observed": {"d": {"note": "x broke", "ran": ["x"]}, "e": "", "f": ""}, "failed": ["d"], "open": ["e", "f"],
                   "verdict": "FAIL"}


def test_a_criterion_is_the_and_of_its_own_checks_and_a_part_check_is_asked_once(tmp_path):
    """One probe is one observation: listed once however many criteria rest on it, its one answer sent under each
    (critic: asked twice, «held» under one and «did not hold» under the other recorded the denial on both)."""
    html = call(tmp_path, "acts.js", "verdictRows", CRITS, CHECKS)
    assert html.count('name="vc-3"') == 3 and 'name="vc-4"' not in html            # x, y, p, z → p is index 2, z index 3
    assert html.count("— under d, e") == 1 and 'name="vv-2"' in html and 'name="vv-0"' not in html
    assert " checked" not in html and 'type="checkbox"' not in html               # …nothing answered for him
    out = call(tmp_path, "acts.js", "verdictOf", CRITS, CHECKS,
               {"verdicts": [None, None, "pass"], "notes": ["ran x, y", "ran z", "f looked right"],
                "checks": {"0": "held", "1": "held", "2": "failed", "3": "held"}}, True)
    assert out["verdict"] == "PASS" and out["failed"] == [] and out["open"] == []
    assert out["observed"]["d"]["failing"] == ["p"] and out["observed"]["e"]["failing"] == ["p"]
    out = call(tmp_path, "acts.js", "verdictOf", CRITS, CHECKS,
               {"verdicts": [None, None, "fail"], "checks": {"0": "held", "1": "held", "2": "held", "3": "held"}})
    assert out["failed"] == ["f"] and out["verdict"] == "FAIL"
    acts = (HERE.parent / "gfso" / "web" / "js" / "acts.js").read_text(encoding="utf-8")
    assert "if (!v.verdict) return notice(" in acts and "const carries" not in acts


def test_where_another_checks_it_a_part_that_did_not_hold_fails_its_criteria(tmp_path):
    """Only the person at a node he checks himself may PASS over a part's failing check (`checks_it_himself`); for anyone
    else the divergence is the criterion's fail (Inv-2) and the engine refuses that PASS (critic, 12-02)."""
    said = {"notes": ["a", "b", "c"], "verdicts": [None, None, "pass"], "checks": {"0": "held", "1": "held", "2": "failed", "3": "held"}}
    out = call(tmp_path, "acts.js", "verdictOf", CRITS, CHECKS, said)
    assert out["failed"] == ["d", "e"] and out["verdict"] == "FAIL" and "failing" not in out["observed"]["d"]
    html = call(tmp_path, "acts.js", "verdictRows", CRITS, CHECKS, False)
    assert "fails the criteria it stands under" in html and "the one who split it" not in html


def test_a_pass_needs_a_line_on_every_criterion_and_a_check_taken_back_claims_nothing(tmp_path):
    said = {"notes": ["a", "", "c"], "verdicts": [None, None, "pass"], "checks": {"0": "held", "1": "held", "2": "held", "3": "held"}}
    out = call(tmp_path, "acts.js", "verdictOf", CRITS, CHECKS, said, True)
    assert out["verdict"] is None and out["open"] == ["e"]                       # …a check in words is credited by its line
    said = {"notes": ["x broke", "", ""], "checks": {"0": "failed", "2": "no"}}
    out = call(tmp_path, "acts.js", "verdictOf", CRITS, CHECKS, said, True)
    assert out["observed"]["d"] == {"note": "x broke", "ran": ["x"]}             # …«not run» after a stray click: not sent
def run_panel(tmp_path, vr):
    return run(tmp_path, f"""const {{S}} = await import(page('state.js'));
const {{verdict}} = await import(page('panel.js'));
S.tasks = [{{id: {json.dumps(PART)}, name: 'the stub'}}]; S.graph = {{nodes: [], parties: []}}; S.me = {{signs_as: []}};
say([...verdict({{vr: {json.dumps(vr, default=str)}}}).matchAll(/<div class="pn-note check-fail">([^<]*)<\/div>/g)].map(m => m[1]));""")


def test_what_his_record_will_be_is_the_engines_word_not_the_pages_guess(tmp_path):
    """`my_record` on the node's read (engine: checks_it_himself, whose check decides) — never a guess from `checker`: an
    internal node no one was appointed to check read «self» and the page promised a PASS the engine refused (critic 12-02)."""
    beside = {"is_the_verdict": False, "checks_it_himself": False, "decided_by": "validator"}
    v = {"verdict": "PASS", "failed": [], "open": []}
    assert "stands beside the validator's check" in call(tmp_path, "acts.js", "introOf", beside)
    assert call(tmp_path, "acts.js", "totalOf", v, beside) == "Will add beside it: PASS"
    assert call(tmp_path, "acts.js", "totalOf", v, {**beside, "is_the_verdict": True, "checks_it_himself": True}) == "Will record: PASS"
    assert "stands beside" not in call(tmp_path, "acts.js", "introOf", None)
    acts = (HERE.parent / "gfso" / "web" / "js" / "acts.js").read_text(encoding="utf-8")
    assert "d.checker === 'self'" not in acts and "himselfOf(mine)" in acts


@pytest.mark.parametrize("checker, passes", [("self", True), ("validator", False)])
def test_what_the_form_sends_by_the_engines_my_record_is_what_the_engine_takes(tmp_path, checker, passes):
    """End to end: the node read as the page reads it gives `my_record`; the form's own verdictOf over «own check held, the
    part's did not hold» sends what that says — at a seam he checks himself a PASS carrying the split's denial, which the
    engine records; where the validator checks it, the part's divergence fails the criterion, a FAIL the engine takes."""
    e = _delivered(tmp_path, checker=checker)
    own = T.get_task(e, SEAM)["criteria"][0]["probe_ids"][0]
    with _as(PAGE):
        mine = T.get_task(e, SEAM)["my_record"]
    assert mine["checks_it_himself"] is passes
    out = call(tmp_path, "acts.js", "verdictOf", ["d"], checks_of(e, own),
               {"notes": ["ran both on the delivered tree"], "checks": {"0": "held", "1": "failed"}}, mine["checks_it_himself"])
    assert out["verdict"] == ("PASS" if passes else "FAIL"), out
    with _as(PAGE):
        rec = T.record_verdict(e, SEAM, out["verdict"], reviewer="user", observed=out["observed"],
                               failed_criteria=out["failed"])
    assert rec.get("recorded") is not False, rec
    if passes:
        assert T.get_verdict(e, SEAM)["split_denied"] == {"d": [PART]}


def test_a_part_seen_holding_under_a_failed_criterion_is_credited(tmp_path):
    """Own check did not hold, the part's held: the form sends the part as `held`, and the engine records it holding —
    sent as `ran` alone it read «not shown holding» under the FAIL (engine f17de271)."""
    e = _delivered(tmp_path)
    own = T.get_task(e, SEAM)["criteria"][0]["probe_ids"][0]
    out = call(tmp_path, "acts.js", "verdictOf", ["d"], checks_of(e, own),
               {"notes": ["d's own check printed an error"], "checks": {"0": "failed", "1": "held"}}, True)
    assert out["verdict"] == "FAIL" and out["observed"]["d"]["held"] == [_pid(e)], out
    with _as(PAGE):
        rec = T.record_verdict(e, SEAM, "FAIL", reviewer="user", observed=out["observed"], failed_criteria=out["failed"])
    assert rec.get("recorded") is not False and not rec.get("contradictory"), rec
    assert PART not in str(T.get_verdict(e, SEAM).get("parts_not_shown_holding") or {}), T.get_verdict(e, SEAM)


def test_his_own_check_in_words_answered_held_is_sent_held_and_the_engine_records_the_pass(tmp_path):
    """A check in words is performed only by `held` (`accounting.performed`): the node's OWN check answered «held» is sent
    there, not as `ran` alone — sent so, the engine refused every page PASS over a node whose own check is in words."""
    e, pid = make_engine(check_interval=10_000), probe_id("c", READ)
    e.start()
    try:
        T.create_task(e, "n", {"description": "a table of the prompt", "criteria": [
            {"name": "c", "description": "the table covers the prompt", "check": [READ]}]}, "user")   # his own goal
        T.signal(e, "n", "ACCEPT", "user")
        T.signal(e, "n", "DELIVER", "user", result="table.md")
        out = call(tmp_path, "acts.js", "verdictOf", ["c"], [[{"id": pid, "what": "read"}]],
                   {"notes": ["read the table against prompt.md: both behaviours there"], "checks": {"0": "held"}})
        assert out["verdict"] == "PASS" and out["observed"]["c"]["held"] == [pid], out
        rec = T.record_verdict(e, "n", "PASS", reviewer="bob", observed=out["observed"])
        assert rec.get("recorded") is not False, rec
        assert T.get_verdict(e, "n")["verdict"] == "PASS"
    finally:
        e.stop()


def test_the_form_is_offered_only_where_his_word_is_the_check():
    """«я же не валидатор? разве не валидатор должен мне издателю приносить что он прогонял» (the author, 12-02): where the
    validator or a named party checks the node his act is the signature, Pass|Fail over their report; «Record verdict» —
    his own record of the check — only where the engine says his record IS the verdict (`my_record.is_the_verdict`)."""
    panel = (HERE.parent / "gfso" / "web" / "js" / "panel.js").read_text(encoding="utf-8")
    assert "can(s, 'V') && d.my_record?.is_the_verdict && [checker('record_verdict')" in panel
