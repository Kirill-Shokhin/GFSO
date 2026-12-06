"""«AI review» reviews the split the person holds on the node for its review, where one stands: the engine reads a node as
it stands unless the draft is named (`draft=true`), and his held edit lands only over an answered review of it. Where the
held act is another party's, or none is held, the live node is reviewed. Measured in Chromium, the server's answers about
the held act given by the test."""
import json

import pytest

from tests.page_in_chromium import browser, opened, served
from tests.test_a_persons_pass_over_a_failing_part_stands import _delivered, _home  # noqa: F401


@pytest.mark.parametrize("by, draft", [("user", True), ("bob", False), (None, False)])
def test_the_press_names_his_held_draft_and_only_his(tmp_path, by, draft):
    e = _delivered(tmp_path)
    sent = []
    with served(e) as url, browser() as b:
        page = opened(b, f"{url}&task=root")
        page.wait_for_timeout(5000)

        def critique(r):
            body = json.loads(r.fetch().text())
            body["draft_review"] = {"draft": "d1", "kind": "decompose", "by": by} if by else None
            r.fulfill(status=200, content_type="application/json", body=json.dumps(body))
        page.route("**/api/tasks/root/critique*", critique)
        page.route("**/api/run/review_decomposition*", lambda r: (sent.append(json.loads(r.request.post_data)),
                   r.fulfill(status=200, content_type="application/json", body=json.dumps({"gate_passed": True}))))
        page.locator("#sidebar button:text-is('AI review')").first.click()
        page.locator("#ask-yes").click()
        page.wait_for_timeout(1500)
    assert sent and sent[0].get("draft", False) is draft, sent
