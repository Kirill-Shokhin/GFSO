"""A PASS/FAIL signal's marks are the newest validator record made since the node's previous signal. A record whose delivery a
new one replaced marks no later round (gfso-dev-draft, op_batch_1203_reads: its record of 17:14 was drawn as the marks of the
18:02 FAIL); a record read before its DELIVER reached the log is still its round's (7168d773: record 3482, DELIVER 3484, PASS
3485). The page's own module runs under node on that data."""
import json

from tests.test_the_page_says_the_record import run

C = ("metrics_read_is_cheap", "joined_tree_holds")


def per(*vs):
    return [{"criterion": c, "verdict": v} for c, v in zip(C, vs)]


# the node's signals as the log has them, and the validator's records with the log length each was made at
AUDIT = [(1, "DELIVER", []), (2, "FAIL", ["joined_tree_holds"]), (3, "DELIVER", []),
         (5, "DELIVER", []), (6, "FAIL", list(C)), (7, "DELIVER", []), (8, "PASS", [])]
HISTORY = [{"verdict": "FAIL", "log_at": 2, "per_criterion": per("pass", "fail")},
           {"verdict": "FAIL", "log_at": 4, "per_criterion": per("pass", "fail")},   # never a signal: delivery 5 replaced it
           {"verdict": "FAIL", "log_at": 6, "per_criterion": per("fail", "fail")},
           {"verdict": "PASS", "log_at": 8, "per_criterion": per("pass", "pass")}]


def test_a_record_that_never_became_a_signal_marks_no_later_round(tmp_path):
    audit = [{"pos": p, "task_id": "n", "signal": s, "failed_criteria": f, "timestamp": f"2026-12-03T16:{p:02d}:00"}
             for p, s, f in AUDIT]
    marks = run(tmp_path, f"""
const {{buildRun}} = await import(page('run.js'));
const r = buildRun({{nodes: [{{id: 'n'}}], tasks: [{{id: 'n', spec: {{criteria: {json.dumps([{"name": c} for c in C])}}}}}],
    audit: {json.dumps(audit)}, calls: [], verdicts: {{n: {{history: {json.dumps(HISTORY)}}}}}}});
say(r.audit.filter(a => a.signal !== 'DELIVER').map(a => [a.pos, (a.per_criterion || []).map(x => x.verdict)]));""")
    assert marks == [[2, ["pass", "fail"]], [6, ["fail", "fail"]], [8, ["pass", "pass"]]], marks


def test_a_record_read_before_its_delivery_reached_the_log_is_its_rounds(tmp_path):
    audit = [{"pos": p, "task_id": "n", "signal": s, "failed_criteria": f, "timestamp": f"2026-12-03T16:{p:02d}:00"}
             for p, s, f in [(1, "DELIVER", []), (4, "DELIVER", []), (5, "PASS", [])]]
    history = [{"verdict": "PASS", "log_at": 2, "per_criterion": per("pass", "pass")}]
    marks = run(tmp_path, f"""
const {{buildRun}} = await import(page('run.js'));
const r = buildRun({{nodes: [{{id: 'n'}}], tasks: [{{id: 'n', spec: {{criteria: {json.dumps([{"name": c} for c in C])}}}}}],
    audit: {json.dumps(audit)}, calls: [], verdicts: {{n: {{history: {json.dumps(history)}}}}}}});
say(r.audit.filter(a => a.signal !== 'DELIVER').map(a => [a.pos, (a.per_criterion || []).map(x => x.verdict)]));""")
    assert marks == [[5, ["pass", "pass"]]], marks
