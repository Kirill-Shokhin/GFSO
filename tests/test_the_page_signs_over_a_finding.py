"""A person's PASS over a finding outside the criteria (engineering's rule, 11-29; his word «В - да»): where the system's
check of this delivery saw something outside the criteria and no one answered it, the engine holds his PASS until he says
why he signs over it (`needs: "justification"`). The page asks before he presses — the rows get_verdict says hold now —
and again where the engine's refusal names them; while the system's run is in course it says to wait; with none standing
PASS goes as before. The page's modules run under node on recorded data (tests/page_in_node.mjs), the server stubbed by
what it answers; how the form looks is the person's acceptance, not this."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="the page's modules run under node")

SEEN = {"what": "the build writes a file outside the tree", "evidence": "ls ../ showed out.log", "observed": "observed: x"}


def run(tmp_path, body):
    script = tmp_path / "case.mjs"
    script.write_text(f"import {{page, say}} from {json.dumps((HERE / 'page_in_node.mjs').as_uri())};\n{body}\n",
                      encoding="utf-8")
    out = subprocess.run(["node", str(script)], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout.strip().splitlines()[-1])


def press_pass(tmp_path, verdict, answers, typed=None):
    """Press PASS on node `n` (and, where a form opens and `typed` is given, send it with that reason): the server answers
    `GET …/verdict` with `verdict` and each `POST /api/run/signal` with the next of `answers`. Says what was posted and
    what the form showed."""
    return run(tmp_path, f"""const els = {{}}, posted = [], answers = {json.dumps(answers)};
const el = id => id === 'inline-form' || id.startsWith('sa-') ? (els[id] ||= {{innerHTML: '', value: '', checked: false}}) : null;
globalThis.fetch = async (url, opts = {{}}) => {{
    const body = url.includes('/verdict') ? {json.dumps(verdict)}
        : url.includes('/api/run/signal') ? (posted.push(JSON.parse(opts.body)), answers.shift() || {{accepted: true}}) : {{}};
    return new Response(JSON.stringify(body), {{status: 200, headers: {{'Content-Type': 'application/json'}}}});
}};
const acts = await import(page('acts.js'));
const {{S}} = await import(page('state.js'));
S.reload = async () => {{}}; S.tasks = [{{id: 'n', criteria: [{{name: 'c'}}]}}];
const sink = globalThis.document;                                   // …the form's own fields read back, the rest a sink
globalThis.document = new Proxy({{getElementById: el}}, {{get: (t, k) => k in t ? t[k] : sink[k]}});
await acts.sendAction({{id: 'n', sig: 'PASS'}});
await new Promise(r => setTimeout(r, 50));
const first = el('inline-form').innerHTML;
if ({json.dumps(typed)} !== null && first.includes('sa-text')) {{
    el('sa-text').value = {json.dumps(typed or '')};
    await acts.submitActionForm({{id: 'n', sig: 'PASS', over: '1'}});
    await new Promise(r => setTimeout(r, 50));
}}
say({{posted, form: first}});""")


def test_with_nothing_standing_pass_goes_as_before(tmp_path):
    said = press_pass(tmp_path, {"verdict": "PASS", "outside": [{**SEEN, "holds": False}]}, [])
    assert said["posted"] == [{"task_id": "n", "signal": "PASS"}] and said["form"] == ""


def test_a_standing_finding_is_asked_about_before_the_press_and_sent_with_his_reason(tmp_path):
    said = press_pass(tmp_path, {"verdict": "PASS", "outside": [{**SEEN, "holds": True}]}, [], typed="  it is my log, meant  ")
    assert "the build writes a file outside the tree" in said["form"] and "ls ../ showed out.log" in said["form"]
    assert "Why you sign over them" in said["form"]
    assert said["posted"] == [{"task_id": "n", "signal": "PASS", "justification": "it is my log, meant"}]


def test_an_empty_reason_sends_nothing(tmp_path):
    said = press_pass(tmp_path, {"verdict": "PASS", "outside": [{**SEEN, "holds": True}]}, [], typed="   ")
    assert said["posted"] == []


def test_a_refusal_naming_the_rows_opens_the_ask_instead_of_a_refusal(tmp_path):
    held = {"accepted": False, "needs": "justification", "refused_by": "rule", "error": "cannot PASS … yet",
            "outside": [{**SEEN, "run_in_course": False}]}
    said = press_pass(tmp_path, {"verdict": "PASS", "outside": []}, [held], typed="seen, harmless")
    assert said["posted"] == [{"task_id": "n", "signal": "PASS"},
                              {"task_id": "n", "signal": "PASS", "justification": "seen, harmless"}]
    assert "the build writes a file outside the tree" in said["form"]


def test_while_the_systems_run_is_in_course_it_says_to_wait(tmp_path):
    # …before the press, as get_verdict says it (a row holding while the system's run still observes it): nothing is sent
    said = press_pass(tmp_path, {"verdict": None, "outside": [{**SEEN, "holds": True, "run_in_course": True}]}, [],
                      typed="anything")
    assert "still running" in said["form"] and "sa-text" not in said["form"] and said["posted"] == []
    # …and where only the refusal says it
    held = {"accepted": False, "needs": "justification", "refused_by": "rule", "error": "…",
            "outside": [{**SEEN, "run_in_course": True}]}
    said = press_pass(tmp_path, {"verdict": None, "outside": []}, [held], typed="anything")
    assert "still running" in said["form"] and "sa-text" not in said["form"]
    assert said["posted"] == [{"task_id": "n", "signal": "PASS"}]          # …nothing more is sent
