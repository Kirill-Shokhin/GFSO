"""No control of the page falls to the browser's default look (the author, 2026-12-02: «кнопки send cancel и send fail имеют
неверный дизайн. также как и чекбоксы … проблема у тебя систематическая»): every kind of control has the page's own base
style, and every `btn` names its tone. How it looks is the person's acceptance, not this."""
import re
from pathlib import Path

import pytest

WEB = Path(__file__).resolve().parent.parent / "gfso" / "web"
CSS = re.sub(r"/\*.*?\*/", "", (WEB / "gfso.css").read_text(encoding="utf-8"), flags=re.S)
SOURCES = [WEB / "index.html", *sorted((WEB / "js").glob("*.js"))]


def declared(selector):
    return " ".join(body for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", CSS) if " ".join(sel.split()) == selector)


@pytest.mark.parametrize("selector, says", [
    (":where(button, input, select, textarea)", ("font-family: inherit", "color: inherit")),
    (":where(button)", ("background", "border")),
    (":where(input:not([type=checkbox]):not([type=radio]), select, textarea)", ("background", "border", "border-radius")),
    ("input[type=checkbox], input[type=radio]", ("appearance: none", "width", "height", "border")),
    ("input::-webkit-calendar-picker-indicator", ("background: url(",)),
    ("input[type=number]", ("appearance: textfield",)),
    (".btn", ("background", "color", "border")),
])
def test_a_control_has_the_pages_base_style(selector, says):
    body = declared(selector)
    assert all(s in body for s in says), (selector, body)


def test_every_btn_names_its_tone():
    bare = [(f.name, cls) for f in SOURCES for cls in re.findall(r'class="(btn(?: [^"]*)?)"', f.read_text(encoding="utf-8"))
            if not re.search(r"btn-(green|orange|blue|red|purple|muted|primary|goal|send)\b|\$\{", cls)]
    assert not bare, bare
