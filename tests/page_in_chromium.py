"""The page in a real browser for a test: the app served on a port of its own, opened in Playwright's bundled Chromium. A
test imports `served` and `browser`; where Playwright or its Chromium is not installed, it is skipped, saying so."""
import contextlib
import socket
import threading
import time

import pytest
import uvicorn

from gfso import config
from gfso.api.server import create_app

CY = "document.getElementById('cy')._cyreg.cy"


@contextlib.contextmanager
def served(engine):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    web = uvicorn.Server(uvicorn.Config(create_app(engine), host="127.0.0.1", port=port, log_level="error", **config.UVICORN))
    run = threading.Thread(target=web.run, daemon=True)
    run.start()
    try:
        while not web.started:
            time.sleep(0.02)
        yield f"http://127.0.0.1:{port}/?project={engine.project_name or 'default'}"
    finally:
        web.should_exit = True
        run.join(10)


@contextlib.contextmanager
def browser():
    api = pytest.importorskip("playwright.sync_api")
    with api.sync_playwright() as p:
        try:
            b = p.chromium.launch()
        except api.Error as e:
            pytest.skip(f"no Chromium of Playwright's here: {str(e)[:80]}")
        try:
            yield b
        finally:
            b.close()


def opened(b, url, width=1440, height=900):
    page = b.new_page(viewport={"width": width, "height": height})
    page.goto(url, wait_until="load")
    page.wait_for_function("() => document.getElementById('cy')?._cyreg?.cy?.nodes().length > 0", timeout=60_000)
    return page
