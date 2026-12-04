"""On a delivered node its issuer has not signed, the criteria's marks and the verdict line say one thing: the count is the
report's and says it is unsigned, and the round nobody signed is no ⊥ beside it (the author, 2026-12-02: «написано 3/3 pass
на критерия но значки стоят перпендикуляры»). The panel's module runs under node (tests/page_in_node.mjs)."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from gfso.api.server import create_app
from tests.test_a_persons_pass_over_a_failing_part_stands import SEAM, T, _delivered, _pid, _seen

HERE = Path(__file__).resolve().parent
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="the page's modules run under node")
FAILED = {"n": 1, "verdict": "FAIL", "failed": ["a"], "per": None}
OPEN = {"n": 2, "verdict": None, "failed": []}


def drawn(tmp_path, rounds, state="VALIDATING", verdict="pass", pending=True, current=True):
    crits = [{"name": n, "description": n, "check": []} for n in "ab"]
    vr = {"verdict": "PASS", "current": current, "provenance": "instrument", "per_criterion": [{"criterion": n, "verdict": verdict} for n in "ab"]}
    script = tmp_path / "case.mjs"
    script.write_text(f"""import {{page, say}} from {json.dumps((HERE / 'page_in_node.mjs').as_uri())};
const {{criteria, strip}} = await import(page('panel.js'));
const rounds = {json.dumps(rounds)};
say({{html: criteria({{d: {{id: 'n', state: '{state}', criteria: {json.dumps(crits)}}}, vr: {json.dumps(vr)}, rounds}}),
     strip: strip(rounds, 'a', {json.dumps(verdict)}, {json.dumps(pending)})}});""", encoding="utf-8")
    out = subprocess.run(["node", str(script)], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout.strip().splitlines()[-1])


def test_the_count_says_it_is_an_unsigned_report(tmp_path):
    html = drawn(tmp_path, [FAILED, OPEN])["html"]
    assert "not signed" in html and "validator&#39;s report" in html.replace("'", "&#39;") and "is pending" in html
    assert "earlier round, signed" in html                    # the mark of his own FAIL says whose and which it is
    signed = drawn(tmp_path, [FAILED, {**OPEN, "verdict": "PASS"}], state="DONE")["html"]
    assert "not signed" not in signed and "in the report" not in signed


@pytest.mark.parametrize("state, rounds, current", [("ESCALATED", [FAILED, OPEN], True), ("CANCELLING", [FAILED, OPEN], True),
                                                    ("ESCALATED", [OPEN], False), ("ESCALATED", [FAILED], True)])
def test_where_nobody_can_sign_the_report_it_is_only_called_a_report(tmp_path, state, rounds, current):
    html = drawn(tmp_path, rounds, state=state, current=current, pending=False)["html"]
    assert "pass in the report" in html and "pending" not in html
    assert ("signed is in History" in html) is any(r["verdict"] for r in rounds)      # …never sent to a signature there is not


def test_the_unsigned_round_is_no_mark_and_no_bottom(tmp_path):
    got = drawn(tmp_path, [FAILED, OPEN])
    assert got["strip"].count("<svg") == 1 and "mk-none" not in got["strip"]
    assert "⊥" not in got["html"]


@pytest.mark.parametrize("state", ["CANCELLING", "ABANDONED", "ESCALATED"])
def test_a_closed_or_escalated_node_never_reads_an_unsigned_report_as_a_signature(tmp_path, state):
    html = drawn(tmp_path, [FAILED, OPEN], state=state, pending=False)["html"]
    assert "pass in the report" in html and "Not checked yet" not in html
    # …one mark a criterion, round 1's: ✗ for `a`, ⊥ for `b`, which that FAIL did not name; none for the unsigned round
    strips = re.findall(r'<span class="cr-strip">.*?</svg></span>', html, re.S)
    assert [x.count("<svg") for x in strips] == [1, 1] and html.count("mk-none") == 1, strips
    assert "earlier round, signed" in html


def test_an_old_signed_round_keeps_its_own_value(tmp_path):
    """The report's pass is never lent to a round whose FAIL did not name the criterion."""
    got = drawn(tmp_path, [{**FAILED, "failed": ["b"]}, OPEN])
    assert got["strip"].count("mk-none") == 1 and "v-6" in got["strip"]      # ⊥, the canon's sign (the author, 12-04)


def test_with_no_report_the_open_round_stands(tmp_path):
    assert drawn(tmp_path, [FAILED, OPEN], verdict=None, pending=False)["strip"].count("<svg") == 2


def test_an_undecided_criterion_of_the_report_keeps_the_rows_alike(tmp_path):
    assert drawn(tmp_path, [FAILED, OPEN], verdict="undecided")["strip"].count("<svg") == 1


def test_the_reports_pass_is_not_lent_to_a_round_he_failed(tmp_path):
    """The count's report says PASS, his FAIL named only `b`: `a` of that round is no pass (⊥, as `b` of the one before)."""
    html = drawn(tmp_path, [{**FAILED, "n": 0}, {**FAILED, "failed": ["b"]}], state="ESCALATED", pending=False)["html"]
    assert html.count("mk-none") == 2 and "PASS	Round 1" not in html


def test_the_engines_own_record_through_his_fail_and_a_new_delivery(tmp_path, monkeypatch):
    """A report PASS, his FAIL over it, rework, a new delivery — each read as the engine serves it."""
    monkeypatch.setenv("GFSO_AGENTS_PATH", str(tmp_path / "agents.json"))
    monkeypatch.setenv("GFSO_L2_GATE", "0")
    e = _delivered(tmp_path)
    door = TestClient(create_app(e))

    def read():
        d, vr = door.get(f"/api/tasks/{SEAM}").json(), door.get(f"/api/tasks/{SEAM}/verdict").json()
        script = tmp_path / "real.mjs"
        script.write_text(f"""import {{page, say}} from {json.dumps((HERE / 'page_in_node.mjs').as_uri())};
const {{criteria}} = await import(page('panel.js')), {{roundsOf}} = await import(page('run.js'));
const {{S}} = await import(page('state.js')), d = {json.dumps(d)};
S.graph = {{nodes: [{{id: d.parent_id, assignee: 'user'}}]}};
say(criteria({{d, vr: {json.dumps(vr)}, rounds: roundsOf(d.audit, d.id)}}));""", encoding="utf-8")
        out = subprocess.run(["node", str(script)], capture_output=True, text=True, encoding="utf-8", timeout=60)
        assert out.returncode == 0, out.stderr
        return d["state"], json.loads(out.stdout.strip().splitlines()[-1])

    assert T.record_verdict(e, SEAM, "PASS", reviewer="user", observed=_seen(held=[_pid(e)])).get("recorded") is not False
    state, html = read()
    assert state == "VALIDATING" and "pass, not signed" in html and "signature of user is pending" in html
    T.signal(e, SEAM, "FAIL", "user", failed_criteria=["d"])
    e.wait_idle()
    state, html = read()
    assert state == "REWORKING" and "pending" not in html and "earlier delivery" not in html, html   # none came after it
    assert "pass in the report" in html
    T.signal(e, SEAM, "DELIVER", "bob", result="again")
    e.wait_idle()
    state, html = read()
    assert state == "VALIDATING" and "pass, earlier delivery" in html and "pending" not in html, html
    assert "earlier round, signed" in html and "mk-none" not in html
