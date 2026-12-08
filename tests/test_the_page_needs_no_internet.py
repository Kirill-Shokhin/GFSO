"""The page loads nothing from outside its own server (the author, 12-02: «лол что значит без интернета граф не
нарисуется. надо убирать зависимость»): the graph's libraries and the type faces are served from `web/js/vendor/` through the page's one door for its files, each script
byte-identical to the CDN file it replaced (its pinned sha384 checked here), and the page's policy names no outside host."""
import base64
import builtins
import hashlib
import io
import os
import re
from urllib.parse import unquote
from pathlib import Path

import pytest

from tests.test_the_ui_door_is_served import client  # noqa: F401

WEB = Path(__file__).resolve().parent.parent / "gfso" / "web"


def test_no_page_file_names_an_outside_host():
    files = [WEB / "index.html", WEB / "tokens.css", WEB / "gfso.css", *(WEB / "js").glob("*.js"), WEB / "js" / "vendor" / "fonts.css"]
    hosts = {f.name: re.findall(r"https?://(?!127\.0\.0\.1|localhost|www\.w3\.org)[\w.-]+", f.read_text(encoding="utf-8"))
             for f in files}
    assert not any(hosts.values()), hosts


def test_each_vendored_script_is_served_and_holds_its_pinned_hash(client):
    page = client.get("/").text
    pinned = re.findall(r'<script defer src="(/js/vendor/[^"]+)"\s+integrity="sha384-([^"]+)"', page)
    assert len(pinned) == 3, pinned
    for src, sha in pinned:
        r = client.get(src)
        assert r.status_code == 200 and r.headers["content-type"].startswith("text/javascript"), src
        assert base64.b64encode(hashlib.sha384(r.content).digest()).decode() == sha, src


def test_every_face_the_page_names_is_served(client):
    css = client.get("/js/vendor/fonts.css")
    assert css.status_code == 200
    faces = re.findall(r"url\((fonts/[^)]+\.woff2)\)", css.text)
    assert len(faces) >= 3
    for f in faces:
        r = client.get(f"/js/vendor/{f}")
        assert r.status_code == 200 and r.headers["content-type"] == "font/woff2" and r.content[:4] == b"wOF2", f
    assert "@import url('js/vendor/fonts.css')" in client.get("/tokens.css").text


@pytest.mark.parametrize("path", ["..%2Findex.html", "..%2F..%2Fapi%2Fserver.py", "vendor%2F..%2F..%2Ftokens.css",
                                  "vendor/LICENSES.md", "vendor/fonts.woff2", "fonts.css", "vendor"])
def test_the_page_files_door_serves_nothing_else(client, path):
    """Only its modules flat under js/ and the vendored kinds under js/vendor — no way out of js/, no other kind."""
    assert client.get(f"/js/{path}").status_code == 404


def test_the_policy_allows_its_own_origin_alone(client):
    policy = client.get("/", headers={"host": "127.0.0.1:8000"}).headers["content-security-policy"]
    assert "'unsafe-eval'" not in policy
    assert "unpkg" not in policy and "googleapis" not in policy and "gstatic" not in policy
    assert "script-src 'self';" in policy and "font-src 'self';" in policy


@pytest.mark.parametrize("path", ["%2F%2F10.255.255.1%2Fshare%2Fx.js", "%5C%5C10.255.255.1%5Cshare%5Cx.js",
                                  "C:%2FWindows%2Fwin.ini.js", "vendor/fonts.css%00.js", "vendor%5Cdagre.min.js"])
def test_a_name_is_validated_as_text_before_the_disk_is_touched(client, path, monkeypatch):
    """Joined and resolved first, `//host/share/x.js` had Windows open a network share — the account's credentials
    offered, the server frozen ~21 s a request (critic, 12-02); a name that is no page file's is refused before the disk
    is asked anything — what is counted is the asking, not the time it took."""
    asked = []
    for owner, name in ((Path, "is_file"), (Path, "resolve"), (Path, "stat"), (os, "stat"), (os.path, "realpath"),
                        (builtins, "open"), (io, "open")):
        real = getattr(owner, name)
        monkeypatch.setattr(owner, name, lambda *a, _r=real, _n=name, **k: asked.append((_n, str(a[0]))) or _r(*a, **k))
    assert client.get(f"/js/{path}").status_code == 404
    name = re.split(r"[\\/]", unquote(path))[-1]          # …the server reads its own home on a request; never this name
    assert not [a for a in asked if name in a[1] or str(WEB) in a[1]], asked


def test_no_page_file_names_the_old_hosts_even_bare():
    files = [WEB / "tokens.css", WEB / "gfso.css", *(WEB / "js").glob("*.js"), WEB / "js" / "vendor" / "fonts.css"]
    assert not [f.name for f in files if re.search(r"unpkg|googleapis|gstatic", f.read_text(encoding="utf-8"))]
