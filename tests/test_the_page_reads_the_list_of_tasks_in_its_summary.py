"""The page reads the list of tasks in the shape a page draws (`/api/tasks?summary=1`, about a tenth of the whole: 0.32 MB
against 2.7 MB on the development graph), and what needs a node's whole record takes it from the node's own read — the
verdict form lists each criterion's checks as before (the author, 12-04: «страница целиком из 10 сек … ранее загрузка была
сотни мс»). Measured in Chromium."""
import gfso.tools as T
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
