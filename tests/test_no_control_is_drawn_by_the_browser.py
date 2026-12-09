"""No control of the page is drawn at the browser's default look, in any form a delivered node's panel and an executing one's
offers, nor in the modals (the author, 2026-12-02: «кнопки send cancel и send fail имеют неверный дизайн. также как и
чекбоксы … проверить все»). Opened in Chromium, every visible control read; a field shows its focus, a box its tick, a form's
act stands off what is above it and off its Cancel. `GFSO_RECORD=1` keeps a picture of each form in tests/forms/."""
import os
import threading
from datetime import datetime
from pathlib import Path

from gfso.adapters import resources
from gfso.adapters.storage.memory import MemoryStorage
from gfso.core.graph.model import root_issuer_key
from gfso.core.types import AgentId, Criteria, DoneReason, Probe, Spec, State, Task, TaskId
from tests.page_in_chromium import CY, browser, opened, served
from tests.test_a_persons_pass_over_a_failing_part_stands import (PAGE, T, _call, _delivered, _home,  # noqa: F401
                                                                  a_repository, criterion, make_engine)

SHOTS = Path(__file__).with_name("forms")
SCAN = r"""() => { const out = [], own = n => getComputedStyle(document.documentElement).getPropertyValue(n).split(',')[0].replace(/["']/g, '').trim(),
      page = ['--font-body', '--font-mono', '--font-display'].map(own).filter(Boolean), probe = document.createElement('button');
  probe.style.all = 'revert'; document.body.append(probe); const face = getComputedStyle(probe).backgroundColor; probe.remove();
  const plain = document.createElement('input'); plain.style.all = 'revert'; document.body.append(plain); const white = getComputedStyle(plain).backgroundColor; plain.remove();
  for (const el of document.querySelectorAll('button, input, select, textarea')) {
    const r = el.getBoundingClientRect(), c = getComputedStyle(el); if (!r.width || !r.height || c.visibility === 'hidden') continue;
    const t = el.type, why = [], box = t === 'checkbox' || t === 'radio';
    if (el.tagName === 'BUTTON') { if (c.borderTopStyle === 'outset') why.push('border'); if (c.backgroundColor === face) why.push('face'); }
    else if (box) { if (c.appearance !== 'none' && c.opacity !== '0') why.push('box'); }
    else { if (c.borderTopStyle === 'inset') why.push('border'); if (c.backgroundColor === white) why.push('white'); if (el.tagName === 'SELECT' && c.appearance !== 'none') why.push('arrow'); }
    if (!box && !page.some(f => c.fontFamily.includes(f))) why.push('font ' + c.fontFamily);
    const m = el.closest('.modal-content, .modal > div'), mr = m && m.getBoundingClientRect();
    if (mr && r.right > mr.right + 1) why.push('past the edge');
    if (why.length) out.push([el.tagName, el.className, el.innerText || el.id, why.join()]);
  } return out; }"""
SIZES = ((1440, 900), (390, 844))
FORMS = ("Fail", "Cancel", "Edit", "Record verdict", "Challenge", "Block", "Deliver", "Decompose")


def _alone(tmp_path):
    """His own goal, taken and undivided: its panel offers Deliver and Block."""
    a_repository(tmp_path)
    e = make_engine(validate_signals=True, state_timeout=0)
    e.start()
    e.project_name = "p"
    e.workforce.publish_roster({**e.workforce.roster()})
    _call(PAGE, "create_task", e, "root", {"description": "g", "criteria": [criterion("g")]}, assignee="user")
    e.wait_idle()
    T.signal(e, "root", "ACCEPT", "user")
    e.wait_idle()
    return e


def _swept(url, b, e, bad, seen):
    for size in SIZES:
        kept = "" if size[0] > 1000 else "phone_"
        for node in (str(t.id) for t in e.graph.all_tasks()):
            for label in (None, *FORMS):
                page = opened(b, f"{url}&task={node}", *size)
                page.locator("#sidebar .pn-status").first.wait_for(timeout=30_000)
                page.wait_for_timeout(1200)
                button = page.locator(f"#sidebar .pn-foot button:text-is('{label}')")
                if label and not button.count():
                    page.close()
                    continue
                if label:
                    button.first.click()
                    page.wait_for_timeout(600)
                    for box in page.locator("#inline-form input[type=checkbox]").all()[:1]:
                        box.check()
                    for choice in page.locator("#inline-form .seg span").all()[1:2]:
                        choice.click()
                    for pick in page.locator("button:visible:text-is('+ Subtask')").all()[:1]:
                        pick.click()
                if found := page.evaluate(SCAN):
                    bad[f"{node} {label} {size}"] = found
                if label and os.environ.get("GFSO_RECORD") and (label, kept) not in seen:
                    SHOTS.mkdir(exist_ok=True)
                    page.screenshot(path=SHOTS / f"{kept}{label.lower().replace(' ', '_')}.png")
                seen.add((label, kept))
                page.close()


def test_no_control_of_any_form_is_at_the_browsers_look(tmp_path):
    seen, bad = set(), {}
    with browser() as b:
        for name, make in (("seam", _delivered), ("alone", _alone)):
            (tmp_path / name).mkdir()
            e = make(tmp_path / name)
            with served(e) as url:
                _swept(url, b, e, bad, seen)
                for size in SIZES:                      # the question the page asks
                    page = opened(b, url, *size)
                    page.evaluate("() => { import('/js/overlays.js').then(m => { m.askInPage('Run it?', {field: 'why'}); }); }")
                    page.locator("#ask-yes").wait_for(timeout=10_000)
                    if found := page.evaluate(SCAN):
                        bad[f"question {size}"] = found
                    if os.environ.get("GFSO_RECORD"):
                        page.screenshot(path=SHOTS / f"{'' if size[0] > 1000 else 'phone_'}question.png")
                    page.close()
    assert not bad, bad
    assert {label for label, _ in seen} >= set(FORMS), seen


def _kept(page, size, name, bad):
    page.wait_for_timeout(900)
    if found := page.evaluate(SCAN):
        bad[f"{name} {size}"] = found
    if os.environ.get("GFSO_RECORD"):
        page.screenshot(path=SHOTS / f"{'' if size[0] > 1000 else 'phone_'}{name}.png")
    page.close()


def test_the_places_off_a_nodes_panel_are_the_pages_own_too(tmp_path, monkeypatch):
    """A block's answer, the list of projects with a new one's field, the goal's own form with every kind of row, Events' search."""
    bad, running = {}, threading.Event()
    running.set()
    monkeypatch.setattr(resources, "_watch", running)      # the list of projects starts Docker's watcher for the server's life
    if os.environ.get("GFSO_RECORD"):
        SHOTS.mkdir(exist_ok=True)
    e = _alone(tmp_path)
    T.signal(e, "root", "BLOCK", "user", reason="waiting on a key")
    e.wait_idle()
    with served(e) as url, browser() as b:
        for size in SIZES:
            page = opened(b, f"{url}&task=root", *size)
            page.locator("#sidebar button:text-is('Resolve Block')").first.click(timeout=30_000)
            page.locator("#sa-none").check()
            _kept(page, size, "resolve_block", bad)
            page = opened(b, url, *size)
            page.locator("#project-open").click()
            page.wait_for_timeout(900)
            page.evaluate("() => import('/js/overlays.js').then(m => { const f = Object.values(m).find(x => /new-project-name/.test(String(x))); f && f(() => {}); })")
            _kept(page, size, "projects", bad)
            page = opened(b, url, *size)
            page.locator(".dk-tab[data-view='events']").click()
            page.locator(".ev-find").fill("a word")
            _kept(page, size, "events", bad)
            page = b.new_page(viewport={"width": size[0], "height": size[1]})
            page.goto(url + "&goal=1", wait_until="load")
            page.locator("#gp-plan").wait_for(state="attached", timeout=30_000)
            page.wait_for_timeout(1500)
            page.evaluate("() => { const g = document.getElementById('gp-plan').closest('aside'); g.hidden = false; g.classList.remove('hidden'); g.style.display = 'block'; }")
            for add in ("gp-crit", "gp-scope", "gp-risk"):
                page.evaluate(f"() => document.querySelector('[data-action={add}]').click()")
            _kept(page, size, "goal", bad)
    assert not bad, bad


def test_the_scan_names_each_look_it_is_for(tmp_path):
    """Its own control: one control of each kind put back to the browser's look is named — a scan that could not see the grey
    button passed over the very fault (critic)."""
    with served(_alone(tmp_path)) as url, browser() as b:
        page = opened(b, url)
        page.evaluate("""() => { for (const h of ['<button>x</button>', '<input type=checkbox>', '<input value=a>', '<select><option>a</select>']) {
            const d = document.createElement('div'); d.innerHTML = h; d.firstChild.style.all = 'revert'; d.style.cssText = 'position:fixed;top:60px;z-index:99';
            document.body.append(d); } }""")
        assert {f[0] for f in page.evaluate(SCAN)} == {"BUTTON", "INPUT", "SELECT"}
        page.evaluate("() => { const x = document.createElement('button'); x.className = 'btn'; x.textContent = 'grey'; x.style.cssText = 'background:buttonface;position:fixed;top:90px;z-index:99'; document.body.append(x); }")
        assert any("face" in f[3] and f[2] == "grey" for f in page.evaluate(SCAN))
        page.evaluate("() => { const x = document.createElement('input'); x.id = 'pale'; x.style.cssText = 'background:field;position:fixed;top:120px;z-index:99'; document.body.append(x); }")
        assert any("white" in f[3] and f[2] == "pale" for f in page.evaluate(SCAN))


def test_a_box_shows_its_tick_and_a_field_its_focus_and_the_act_stands_apart(tmp_path):
    e = _delivered(tmp_path)
    node = next(t for t in e.graph.all_tasks() if t.state.name == "VALIDATING")
    with served(e) as url, browser() as b:
        page = opened(b, f"{url}&task={node.id}")
        page.locator("#sidebar button:text-is('Fail')").first.click(timeout=30_000)
        box = page.locator("#inline-form input[type=checkbox]").first
        face = "el => getComputedStyle(el).backgroundColor"
        before = box.evaluate(face)
        box.click()
        assert box.is_checked() and box.evaluate(face) != before
        act, cancel = page.locator("#inline-form [data-action='send-signal']"), page.locator("#inline-form [data-action='form-cancel']")
        assert act.evaluate(face) != cancel.evaluate(face)
        # …the form's act wears no signal's colour: the button that opened the form does (the author, 12-04)
        opener = page.locator("#sidebar button:text-is('Fail')").first
        assert act.evaluate(face) != opener.evaluate(face)
        above = page.locator("#inline-form .act-check").last.bounding_box()
        assert act.bounding_box()["y"] - (above["y"] + above["height"]) >= 8
        page.locator("#sidebar .pn-foot button:text-is('Edit')").first.click()
        field, line = page.locator("#edit-modal input").first, "el => getComputedStyle(el).borderTopColor"
        field.wait_for()
        before = field.evaluate(line)
        field.focus()
        page.wait_for_timeout(300)
        assert field.evaluate(line) != before


def _wide_plan():
    store, at = MemoryStorage(), datetime(2026, 12, 2)

    def node(i, parent, state):
        store.save_task(Task(TaskId(i), Spec(i, (Criteria("c", "c", check=(Probe("c", "true"),)),), name=f"a part named {i}"),
                             state=state, parent_id=TaskId(parent) if parent else None, assignee=AgentId("user"),
                             done_reason=DoneReason.PASS if state is State.DONE else None, created_at=at, state_entered_at=at))
    node("root", None, State.EXECUTING)
    for k, state in enumerate((State.EXECUTING, State.OFFERED, State.EXECUTING, State.BLOCKED)):
        node(f"root.{k}", "root", state)
        for m in range(6):
            node(f"root.{k}.{m}", f"root.{k}", State.OFFERED)
    store.store_setting(root_issuer_key(TaskId("root")), "user")
    return make_engine(storage=store)


def test_a_fold_out_row_and_a_text_area_are_the_pages_own(tmp_path):
    e = _delivered(tmp_path)
    node = next(t for t in e.graph.all_tasks() if t.state.name == "VALIDATING")
    with served(e) as url, browser() as b:
        page = opened(b, f"{url}&task={node.id}")
        page.locator("#sidebar button:text-is('Challenge'), #sidebar button:text-is('Cancel')").first.click(timeout=30_000)
        assert page.locator("#inline-form textarea").first.evaluate("el => getComputedStyle(el).resize") == "none"
        left = page.evaluate("""() => [...document.querySelectorAll('details > summary')].filter(el => {
            const c = getComputedStyle(el); return c.display === 'list-item' && c.listStyleType !== 'none'; }).map(el => el.parentElement.className)""")
        assert page.locator("details > summary").count() and not left, left
        marks = page.evaluate("""() => [...document.querySelectorAll('.crit-check > summary, .cr-rest > summary, .ev details > summary, .audit-list details > summary')]
            .map(el => getComputedStyle(el, '::before').content)""")
        assert marks and all(m.startswith('"▸') or m.startswith('"▾') for m in marks), marks


def test_a_folded_parts_frame_is_its_nodes_line_and_the_way_to_a_view_is_a_button(tmp_path, monkeypatch):
    monkeypatch.setenv("GFSO_AGENTS_PATH", str(tmp_path / "agents.json"))
    e = _wide_plan()
    with served(e) as url, browser() as b:
        page = opened(b, f"{url}&task=root.1")   # a part that has parts: a link to a folded grandchild opens its part (the link seam)
        page.wait_for_timeout(3000)
        seen = page.evaluate(f"""() => [...document.querySelectorAll('.cy-fold:not(.kf)')].map(t => {{
            const bc = {CY}.getElementById(t.dataset.node).data('bc'), p = document.createElement('i');
            p.style.color = bc; document.body.append(p); const want = getComputedStyle(p).color; p.remove();
            return [getComputedStyle(t).borderBottomColor, want]; }})""")
        assert len(seen) > 1 and all(got == want for got, want in seen), seen
        show, edit = page.locator("#sidebar .pn-down").first, page.locator("#sidebar .pn-foot button").first
        a, c = show.bounding_box(), edit.bounding_box()
        assert abs(a["height"] - c["height"]) <= 2 and a["width"] < 220, (a, c)
