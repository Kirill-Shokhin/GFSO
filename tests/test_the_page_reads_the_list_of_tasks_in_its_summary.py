"""The page reads the list of tasks in the shape a page draws (`/api/tasks?summary=1`, about a tenth of the whole: 0.32 MB
against 2.7 MB on the development graph), and what needs a node's whole record takes it from the node's own read — the
verdict form lists each criterion's checks as before (the author, 12-04: «страница целиком из 10 сек … ранее загрузка была
сотни мс»). Measured in Chromium."""
import time

import gfso.tools as T
from gfso.core.types import TaskId
from gfso.signin import PAGE
from tests.page_in_chromium import browser, opened, served
from tests.support import REGISTER, a_repository, criterion, make_engine
from tests.test_a_named_party_checks_a_seam import _call
from tests.test_a_persons_pass_over_a_failing_part_stands import SEAM, _delivered, _home  # noqa: F401


def test_the_list_is_read_in_its_summary_and_the_verdict_form_keeps_its_checks(tmp_path):
    e = _delivered(tmp_path)
    with served(e) as url, browser() as b:
        page = b.new_page(viewport={"width": 1440, "height": 900})
        lists = []
        page.on("request", lambda q: lists.append(q.url) if "/api/tasks?" in q.url or q.url.endswith("/api/tasks") else None)
        page.goto(f"{url}&task={SEAM}", wait_until="load")
        page.locator("#sidebar .pn-status").first.wait_for(timeout=30_000)
        page.locator("#sidebar button:text-is('Record verdict')").first.click()
        page.locator("#inline-form .vd-crit").first.wait_for(timeout=10_000)
        own, parts = page.locator("#inline-form .vd-value").count(), page.locator("#inline-form .vd-parts").count()
    assert lists and all("summary=1" in u for u in lists), lists
    assert own >= 1 and parts == 1, (own, parts)


def test_the_plan_is_asked_beside_the_graph_not_after_it(tmp_path):
    e = _delivered(tmp_path)
    with served(e) as url, browser() as b:
        page = b.new_page(viewport={"width": 1440, "height": 900})
        seen = []
        page.on("request", lambda q: seen.append("ask " + q.url.split("?")[0].split("/api/")[-1]) if "/api/" in q.url else None)
        page.on("response", lambda r: seen.append("got " + r.url.split("?")[0].split("/api/")[-1]) if "/api/" in r.url else None)
        page.goto(url, wait_until="load")
        page.wait_for_function("() => document.getElementById('cy')?._cyreg?.cy?.nodes().length > 0", timeout=15_000)
    assert "ask plan" in seen and seen.index("ask plan") < seen.index("got graph"), seen


HOLD_WHOLE_LOG = """(() => { localStorage.setItem('gfso.deck', JSON.stringify({view: 'events'}));
    const f = window.fetch.bind(window); window.fetch = async (u, o) => {
    if (/api\/audit/.test(String(u)) && !/digest=1/.test(String(u))) await new Promise(go => setTimeout(go, 15000));
    return f(u, o); }; })()"""
SEEN = """() => { const S = window.__S, d = document.querySelector('#deck .dk-view');
    return {glance: Object.fromEntries(Object.entries(S.glance?.rounds || S.run?.rounds || {}).map(([k, v]) => [k, v.map(x => [x.verdict, x.delivered])])),
            run: !!S.run, glance_kept: !!S.glance, deck: d?.dataset.view || '', deck_text: (d?.innerText || '').trim(),
            badges: [...document.querySelectorAll('#cy .cy-badge')].map(b => b.innerText.trim()).sort()}; }"""


def _sent_back_twice(tmp_path):
    """His seam to bob, delivered and failed twice: its rounds are drawn as a mark on the graph."""
    a_repository(tmp_path)
    e = make_engine(validate_signals=False, state_timeout=0)
    e.start()
    e.project_name = "p"
    e.workforce.publish_roster({**e.workforce.roster()})
    _call(PAGE, "create_task", e, "root", {"description": "g", "criteria": [criterion("g")]}, assignee="user")
    _call(PAGE, "decompose", e, "root", [{"task_id": SEAM, "assignee": "bob", "covers": ["g"],
                                          "spec": {"description": "d", "criteria": [criterion("d")]}}], accepted_risks=REGISTER)
    e.wait_idle()
    T.signal(e, SEAM, "ACCEPT", "bob")
    e.wait_idle()
    for i in range(2):
        T.signal(e, SEAM, "DELIVER", "bob", result=f"r{i}")
        e.wait_idle()
        T.signal(e, SEAM, "FAIL", "user", failed_criteria=["d"], reason="no")
        e.wait_idle()
    return e


def test_the_graphs_marks_come_from_the_logs_digest_and_nothing_else_does(tmp_path):
    """With the whole log held back the graph's rounds are built from the digest (`S.glance`); the run every other view reads
    (`S.run`) is not, so the person's saved deck tab draws nothing from it (critics, 12-06: Events, Progress and the timeline
    drawn from the digest said wrong figures). The whole log, come, builds the same rounds and draws the tab."""
    e = _sent_back_twice(tmp_path)
    with served(e) as url, browser() as b:
        page = b.new_page(viewport={"width": 1440, "height": 900})
        page.add_init_script(HOLD_WHOLE_LOG)
        page.goto(url, wait_until="load")
        page.evaluate("async () => { window.__S = (await import('/js/state.js')).S; }")
        page.wait_for_function(f"() => !!window.__S.glance?.rounds?.['{SEAM}']?.length", timeout=10_000)
        page.wait_for_timeout(6000)       # past the deck's 5 s bound on the whole read
        early = page.evaluate(SEEN)
        page.wait_for_function("() => window.__S.run && document.querySelector('#deck .dk-view')?.dataset.view === 'events'",
                               timeout=20_000)
        late = page.evaluate(SEEN)
    assert not early["run"] and early["deck"] == "" and early["deck_text"] == "", early
    assert early["glance"][SEAM] and early["glance"] == late["glance"], (early, late)
    # …what the person sees: the graph's round marks drawn before the whole log, the same after it; the digest's run let go
    assert "2" in early["badges"] and not late["glance_kept"], (early, late)


def test_a_quiet_load_asks_the_frontier_once(tmp_path):
    """A load where nothing moves asks next_steps once (engineering, 12-08: four to six times, ~1 s each)."""
    e = _delivered(tmp_path)
    with served(e) as url, browser() as b:
        page = b.new_page(viewport={"width": 1440, "height": 900})
        asked = []
        page.on("request", lambda q: asked.append(q.url) if "/api/run/next_steps" in q.url else None)
        page.goto(url, wait_until="load")
        page.wait_for_function("() => document.querySelector('#deck .dk-strip')?.innerText.trim()", timeout=20_000)
        page.wait_for_timeout(6000)
    assert len(asked) == 1, asked


def test_the_decks_sum_is_the_servers_and_the_calls_are_read_for_a_view_that_draws_them(tmp_path):
    """The deck's line «spent · run» is the server's sum (~340 B), never the ledger's calls one by one (~2 MB on the
    development graph, engineering 12-08); the calls are read once Spend is opened, and its money is the same."""
    e = _delivered(tmp_path)
    e.record_llm_usage("executor", [{"at": int(time.time()) - 600, "duration_ms": 30_000, "cost_usd": 0.25,
                                     "input_tokens": 100, "output_tokens": 10}], TaskId(SEAM))
    with served(e) as url, browser() as b:
        page = b.new_page(viewport={"width": 1440, "height": 900})
        asked = []
        page.on("request", lambda q: asked.append(q.url.split("/api/")[-1]) if "/api/usage" in q.url or "/api/run/usage" in q.url else None)
        page.goto(url, wait_until="load")
        page.wait_for_function("() => /spent/.test(document.querySelector('#deck .dk-sum')?.innerText || '')", timeout=20_000)
        page.wait_for_timeout(1500)
        sum_line, at_load = page.locator("#deck .dk-sum").inner_text(), list(asked)
        page.locator("#deck .dk-tab[data-view='spend']").click()
        page.wait_for_timeout(3000)
        spend = page.locator("#deck .dk-view").inner_text()
    assert not [u for u in at_load if "detail" in u], at_load
    assert "$0.25" in sum_line and "$0.25" in spend, (sum_line, spend)
    assert len([u for u in asked if "detail" in u]) == 1, asked


def test_without_the_ledger_read_whole_the_panel_says_its_models_and_a_remembered_spend_draws_no_zeros(tmp_path):
    """The panel's «Model calls» are read from its node's own calls; a deck left on Spend draws nothing until the calls
    come, then their money — never «— spent» under a sum line saying $0.25 (critic, 12-08)."""
    e = _delivered(tmp_path)
    e.record_llm_usage("executor", [{"at": int(time.time()) - 600, "duration_ms": 30_000, "cost_usd": 0.25,
                                     "input_tokens": 100, "output_tokens": 10}], TaskId(SEAM))
    with served(e) as url, browser() as b:
        page = b.new_page(viewport={"width": 1440, "height": 900})
        page.add_init_script("""(() => { localStorage.setItem('gfso.deck', JSON.stringify({view: 'spend'}));
            const f = window.fetch.bind(window); window.fetch = async (u, o) => {
            if (/api\/usage\?detail/.test(String(u))) await new Promise(go => setTimeout(go, 4000)); return f(u, o); }; })()""")
        page.goto(f"{url}&task={SEAM}", wait_until="load")
        page.wait_for_function("() => /Model calls/.test(document.getElementById('pn-by')?.innerText || '')", timeout=15_000)
        early = page.locator("#deck .dk-view").inner_text()
        page.wait_for_function("() => /0\.25/.test(document.querySelector('#deck .dk-view')?.innerText || '')", timeout=20_000)
    assert "0.25" not in early and "—" not in early, early


def _booked(tmp_path):
    e = _delivered(tmp_path)
    e.record_llm_usage("executor", [{"at": int(time.time()) - 600, "duration_ms": 30_000, "cost_usd": 0.25,
                                     "input_tokens": 100, "output_tokens": 10}], TaskId(SEAM))
    return e


def _deck_page(b, url, script, view):
    page = b.new_page(viewport={"width": 1440, "height": 900})
    asked = []
    page.on("request", lambda q: asked.append(q.url) if "/api/usage?detail" in q.url else None)
    page.add_init_script("(() => { localStorage.setItem('gfso.deck', JSON.stringify({view: '%s'})); %s })()" % (view, script))
    page.goto(url, wait_until="load")
    return page, asked


def test_a_failed_read_of_the_calls_is_asked_again_only_with_the_next_read_of_the_run(tmp_path):
    """A 500 on the calls asked them again at once, ~400 times a second, the view blank (critic, 12-08)."""
    e = _booked(tmp_path)
    with served(e) as url, browser() as b:
        page, _ = _deck_page(b, url, """const f = window.fetch.bind(window); window.__n = 0; window.fetch = async (u, o) =>
            /api\/usage\?detail/.test(String(u)) ? (window.__n++, new Response('no', {status: 500})) : f(u, o);""", "spend")
        page.wait_for_timeout(6000)
        n = page.evaluate("() => window.__n")
    assert 1 <= n <= 3, n


def test_a_view_of_the_calls_opened_before_the_run_is_read_is_drawn_when_both_come(tmp_path):
    """Opened while the whole log was still being read, Timeline stayed blank until other news (critic, 12-08)."""
    e = _booked(tmp_path)
    with served(e) as url, browser() as b:
        page, _ = _deck_page(b, url, """const f = window.fetch.bind(window); window.fetch = async (u, o) => {
            if (/api\/audit/.test(String(u)) && !/digest=1/.test(String(u))) await new Promise(go => setTimeout(go, 8000));
            return f(u, o); };""", "spend")
        page.wait_for_function("() => /0\.25/.test(document.querySelector('#deck .dk-view')?.innerText || '')", timeout=20_000)


def test_with_the_servers_sum_failing_the_money_and_its_tabs_stand_from_the_calls(tmp_path):
    e = _booked(tmp_path)
    with served(e) as url, browser() as b:
        page, _ = _deck_page(b, url, """const f = window.fetch.bind(window); window.fetch = async (u, o) =>
            /api\/run\/usage/.test(String(u)) ? new Response('no', {status: 500}) : f(u, o);""", "in work")
        page.wait_for_function("() => /0\.25/.test(document.querySelector('#deck .dk-sum')?.innerText || '')", timeout=15_000)
        tabs = page.evaluate("() => [...document.querySelectorAll('#deck .dk-tab')].filter(b => !b.hidden).map(b => b.dataset.view)")
    assert "spend" in tabs, tabs


def test_an_attempt_the_next_credential_carried_is_no_unanswered_session_in_the_panel(tmp_path):
    e = _booked(tmp_path)
    e.record_llm_usage("executor", [{"at": int(time.time()) - 500, "duration_ms": 5_000, "cost_usd": 0.0,
                                     "ended": "moved"}], TaskId(SEAM))
    with served(e) as url, browser() as b:
        page = b.new_page(viewport={"width": 1440, "height": 900})
        page.goto(f"{url}&task={SEAM}", wait_until="load")
        page.wait_for_function("() => /Model calls/.test(document.getElementById('pn-by')?.innerText || '')", timeout=15_000)
        by = page.locator("#pn-by").inner_text()
    assert "Unanswered" not in by, by



def test_the_first_frame_waits_for_no_whole_log_narration_or_verdicts(tmp_path):
    """The graph, the deck's line of what is in work and its sum are drawn from the small reads; the whole log, the
    narration and the verdicts (~12 MB on the development graph) are read after — read before, they held the paint past a
    second (engineering, 12-08: 1.66 s cold; the author: «ранее загрузка была сотни мс … для всей страницы»)."""
    e = _booked(tmp_path)
    with served(e) as url, browser() as b:
        page = b.new_page(viewport={"width": 1440, "height": 900})
        page.add_init_script("""(() => { const f = window.fetch.bind(window); window.fetch = async (u, o) => {
            const s = String(u);
            if (/api\/audit/.test(s) && !/digest=1/.test(s) || /api\/verdicts|api\/pipeline/.test(s))
                await new Promise(go => setTimeout(go, 20000));
            return f(u, o); }; })()""")
        page.goto(url, wait_until="load")
        page.wait_for_function("""() => document.getElementById('cy')?._cyreg?.cy?.nodes().length > 0
            && /\S/.test(document.querySelector('#deck .dk-strip')?.innerText || '') && !/reading/.test(document.querySelector('#deck .dk-strip').innerText) && /0\.25/.test(document.querySelector('#deck .dk-sum')?.innerText || '')""",
            timeout=10_000)
