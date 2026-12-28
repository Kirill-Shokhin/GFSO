"""The engine has no project mode (§10.4: autonomy is per task and role): the page shows none anywhere and offers no way to
set one — over a project an earlier build recorded under AUTO too, whose record named it in the header, the projects and the
goal's form."""
import re
import threading
from pathlib import Path

from gfso.adapters import resources
from tests.engines import _engine, _goal
from tests.page_in_chromium import browser, served

WEB = Path(__file__).resolve().parent.parent / "gfso" / "web"
MODE = re.compile(r"\b(mode|solo|semi|auto)\b", re.I)


def test_no_mode_is_read_on_the_page_nor_asked_of_the_server(monkeypatch):
    watched = threading.Event()
    watched.set()
    monkeypatch.setattr(resources, "_watch", watched)      # the list of projects starts Docker's watcher for the server's life
    e = _engine("auto")
    _goal(e, kid_holder="exec-2", holder="exec-1")
    e.read_the_old_mode_record()
    with served(e) as url, browser() as b:
        page, asked = b.new_page(viewport={"width": 1440, "height": 900}), []
        page.on("request", lambda q: asked.append(q.url))
        page.goto(f"{url}&task=root", wait_until="load")
        page.locator(".header .hd-root").first.wait_for(timeout=30_000)
        page.locator("#sidebar .pn-status").first.wait_for(timeout=30_000)
        seen = {}
        for where, press in (("header and panel", None), ("projects", "#project-open"), ("goal form", "#btn-goal")):
            if press:
                page.evaluate("s => document.querySelector(s).click()", press)
                page.wait_for_timeout(1500)
            # …the words read, the hovers with them; a field's own value is a person's
            seen[where] = page.evaluate("""() => [document.body.innerText,
                ...[...document.querySelectorAll('[data-tip]')].map(x => x.dataset.tip)].join('\\n')""")
    assert all(len(t) > 40 for t in seen.values()), seen
    assert not {w: m[0] for w, t in seen.items() if (m := MODE.search(t))}, {w: MODE.findall(t) for w, t in seen.items()}
    assert not [u for u in asked if re.search(r"/api/(run/set_mode|modes)", u)], asked


def test_no_control_of_the_page_sets_a_mode():
    source = "".join(p.read_text(encoding="utf-8") for p in [*(WEB / "js").glob("*.js"), WEB / "index.html"])
    calls = re.findall(r"/api/(?:run/set_mode|modes)|['\"]set-mode['\"]|action:\s*'set-mode'", source)
    assert not calls, calls
