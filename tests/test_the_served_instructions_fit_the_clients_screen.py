"""What a client shows of the served instructions holds every item a fresh agent needs before its first call, in order,
the first line first, and nothing is written past what it shows (the author, 2026-11-15: «считаешь символы и смотришь
что попадает все что надо иначе зачем писать то что не попадет»)."""
import pytest

from gfso.config import CLIENT_KINDS
from gfso.mcp import protocol as P

#: a client cuts the instructions at 4096 units of its own strings, UTF-16 (`protocol`'s docstring)
LIMIT = 4096
FIRST = "# GFSO - the user-agent protocol\n"
#: the items, in the order they must be read: the canon's door, the four said to the person, the seven steps (a chat
#: client's first two one: the machine and the repository are the person's), the way on
REQUIRED = ("`canon(section)`", "**When to use it.**", "**What it gives.**", "**Where it runs.**", "**What it costs**",
            "**The machine", "the repository", "3. **The scheme.**", "4. **The calls.**", "5. **The plan.**",
            "6. **The go.**", "7. **The end.**", "`protocol(section)`")


def _shown(text: str) -> str:
    return text.encode("utf-16-le")[:2 * LIMIT].decode("utf-16-le", errors="ignore")


@pytest.mark.parametrize("ready", [False, True], ids=["as written", "machine ready"])
@pytest.mark.parametrize("kind", CLIENT_KINDS)
def test_the_first_screen_holds_every_required_item_in_order_and_nothing_past_it(kind, ready, monkeypatch):
    monkeypatch.setattr(P.credentials, "held", lambda: ready)
    monkeypatch.setattr(P, "executions", lambda: ready)
    text = P.served(kind)
    shown = _shown(text)
    assert shown == text, f"{kind}: {len(text.encode('utf-16-le')) // 2} units, the client shows {LIMIT}: the rest is never read"
    assert shown.startswith(FIRST)
    at = [shown.lower().find(r.lower()) for r in REQUIRED]
    assert -1 not in at and at == sorted(at), [r for r, i in zip(REQUIRED, at) if i < 0] or "out of order"
