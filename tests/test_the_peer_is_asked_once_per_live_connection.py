"""Who owns a loopback connection's other end is asked of the OS once per live connection — a scan of the whole TCP
table, most of a message's time at the door (measured) — and kept with the server's own object of that socket, never
with its address: an ephemeral port a closed connection freed can be another user's process's next."""
import asyncio
import gc
import http.client
from types import SimpleNamespace

from gfso import signin
from tests.test_every_call_is_timed_where_both_doors_pass import server  # noqa: F401 — the fixture


class _Link(asyncio.Transport):
    """A live connection as the server holds it, closed at will."""
    closing = False

    def is_closing(self):
        return self.closing


def _conn(port=50000):
    return SimpleNamespace(client=("127.0.0.1", port), scope={"server": ("127.0.0.1", 8000)})


def _counted(monkeypatch):
    asked = []
    monkeypatch.setattr(signin, "peer_is_ours", lambda *a: asked.append(a) or True)
    return asked


def test_a_second_request_on_one_connection_asks_the_os_nothing(server, monkeypatch):  # noqa: F811
    _, base, cred = server
    asked, ours = [], signin.peer_is_ours
    monkeypatch.setattr(signin, "peer_is_ours", lambda *a: asked.append(a) or ours(*a))
    c = http.client.HTTPConnection(base.removeprefix("http://"), timeout=30)
    try:
        for _ in range(3):
            c.request("GET", "/api/whoami", headers=cred)
            assert c.getresponse().read()
    finally:
        c.close()
    assert len(asked) == 1, asked                           # …uvicorn's transport reached (`signin.link_of`)


def test_a_new_connection_on_a_reused_address_is_asked_anew(monkeypatch):
    asked, old, new = _counted(monkeypatch), _Link(), _Link()
    signin._of_peer(signin.peer_is_ours, _conn(), old)
    old.closing = True                                      # …closed, and its port taken by the next connection
    signin._of_peer(signin.peer_is_ours, _conn(), new)
    signin._of_peer(signin.peer_is_ours, _conn(), new)
    assert len(asked) == 2, asked


def test_a_closed_connections_entry_is_gone(monkeypatch):
    asked, link = _counted(monkeypatch), _Link()
    signin._of_peer(signin.peer_is_ours, _conn(), link)
    assert link in signin._PEERS
    link.closing = True
    signin._of_peer(signin.peer_is_ours, _conn(), link)
    assert link not in signin._PEERS and len(asked) == 2, "a closing connection is asked of, never remembered"
    gc.collect()
    n = len(signin._PEERS)
    signin._of_peer(signin.peer_is_ours, _conn(), live := _Link())
    assert len(signin._PEERS) == n + 1
    del live
    gc.collect()
    assert len(signin._PEERS) == n, "a connection gone takes its entry"


def test_no_connection_known_is_asked_every_time(monkeypatch):
    asked = _counted(monkeypatch)
    for _ in range(2):
        signin._of_peer(signin.peer_is_ours, _conn(), signin.link_of(lambda: None))
    assert len(asked) == 2
