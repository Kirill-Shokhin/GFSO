"""The page reads the list of tasks in the shape a page draws (`/api/tasks?summary=1`, about a tenth of the whole: 0.32 MB
against 2.7 MB on the development graph), and what needs a node's whole record takes it from the node's own read — the
verdict form lists each criterion's checks as before (the author, 12-04: «страница целиком из 10 сек … ранее загрузка была
сотни мс»). Measured in Chromium."""
from tests.page_in_chromium import browser, opened, served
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
