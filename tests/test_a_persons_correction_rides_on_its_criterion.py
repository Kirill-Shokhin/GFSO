"""A person's correction rides on the criterion it changes. The coherence study (12-05): his corrections stayed in
journals and handoffs and the next session met them re-told with a shift, or not at all; a criterion carries `asked`,
the person's words it states, and 0 of 316 open nodes had it. The move that writes his correction into the node is the
revision made on his words (`user_said` on `edit_criteria` / `revise`): it records them verbatim as `asked` on each
criterion it changes and on no other, the next session reads them on that criterion through `get_task`, and a later
revision that names no words of his keeps them."""
from gfso import tools as T, tools_llm as TL
from gfso.adapters.storage.sqlite import SqliteStorage
from tests.support import REGISTER, criterion, make_engine


def _crit(name: str, text: str, **kw) -> dict:
    return criterion(name, text, **kw)


def _a_part(db=None):
    """root (held by `me`) split into root.a with two criteria, `a1` and `a2`, its executor `w`; over the sqlite file
    `db` where one is named."""
    e = make_engine(storage=SqliteStorage(str(db)) if db else None)
    e.start()
    T.create_task(e, "root", {"description": "goal", "accepted_risks": REGISTER,
                              "criteria": [_crit("g", "the whole holds")]}, assignee="me")
    e.wait_idle()
    T.signal(e, "root", "ACCEPT", "me")
    e.wait_idle()
    T.decompose(e, "root", [{"task_id": "root.a", "covers": ["g"], "assignee": "w", "spec": {
        "description": "a part", "criteria": [_crit("a1", "A1 holds"), _crit("a2", "A2 holds")]}}],
        accepted_risks=REGISTER, agent="me")
    e.wait_idle()
    return e


def _asked(e, tid: str = "root.a") -> dict:
    """{criterion: its `asked`} as the next session reads it."""
    return {c["name"]: c.get("asked") for c in TL.TOOLS["get_task"](e, tid)["criteria"]}


def _correct(e, said: str, **texts) -> dict:
    """The issuer's revision of root.a on the person's words: criteria named in `texts` get the new text, the rest are
    sent as they stand (read-modify-write, no `asked` echoed)."""
    now = {c["name"]: c["description"] for c in TL.TOOLS["get_task"](e, "root.a")["criteria"]}
    out = TL.TOOLS["edit_criteria"](e, "root.a", [_crit(n, texts.get(n, d)) for n, d in now.items()], agent="me",
                                    user_said=said)
    e.wait_idle()
    assert not (out or {}).get("refused"), out
    return out


def test_the_words_are_recorded_verbatim_on_the_criterion_the_revision_changes_and_on_no_other():
    e = _a_part()
    said = "нет, A1 — это про понимание, а не про продолжение"
    _correct(e, said, a1="A1 holds of understanding")
    assert _asked(e) == {"a1": said, "a2": None}, _asked(e)
    e.stop()


def test_each_correction_stays_on_its_own_criterion():
    e = _a_part()
    first, second = "A1: words one", "A2: words two"
    _correct(e, first, a1="A1 restated")
    _correct(e, second, a2="A2 restated")
    assert _asked(e) == {"a1": first, "a2": second}, _asked(e)
    e.stop()


def test_a_later_revision_that_names_no_words_keeps_them():
    e = _a_part()
    said = "A1 as he said it"
    T.edit_criteria(e, "root.a", [_crit("a1", "A1 restated", asked=said), _crit("a2", "A2 holds")], agent="me")
    e.wait_idle()
    assert _asked(e)["a1"] == said, "the door does not record words given on the criterion itself"
    now = {c["name"]: c["description"] for c in TL.TOOLS["get_task"](e, "root.a")["criteria"]}
    TL.TOOLS["edit_criteria"](e, "root.a", [_crit(n, d + (" (reworded)" if n == "a1" else "")) for n, d in now.items()],
                              agent="me", user_said="")
    e.wait_idle()
    assert _asked(e) == {"a1": said, "a2": None}, f"an empty `user_said` named words: {_asked(e)}"
    e.stop()


def test_the_words_survive_a_restart(tmp_path):
    e = _a_part(tmp_path / "g.db")
    said = "A1, as he said it before the restart"
    _correct(e, said, a1="A1 restated")
    e.stop()
    e = make_engine(storage=SqliteStorage(str(tmp_path / "g.db")))
    e.start()
    assert _asked(e)["a1"] == said, _asked(e)
    e.stop()


def test_a_whole_revision_on_his_words_records_them_as_edit_criteria_does():
    e = _a_part()
    said = "A2 — so he said it, through revise"
    out = TL.TOOLS["revise"](e, "root.a", {"description": "a part", "criteria": [_crit("a1", "A1 holds"),
                                                                               _crit("a2", "A2 restated")]},
                             agent="me", user_said=said)
    e.wait_idle()
    assert not (out or {}).get("refused"), out
    assert _asked(e) == {"a1": None, "a2": said}, _asked(e)
    e.stop()


def test_an_executors_revision_is_refused_and_writes_nothing():
    e = _a_part()
    out = TL.TOOLS["edit_criteria"](e, "root.a", [_crit("a1", "A1 as the executor would have it"), _crit("a2", "A2 holds")],
                                    agent="w", user_said="words the executor claims")
    e.wait_idle()
    assert (out or {}).get("refused") or (out or {}).get("error"), out
    t = TL.TOOLS["get_task"](e, "root.a")
    assert {c["name"]: (c["description"], c.get("asked")) for c in t["criteria"]} == {
        "a1": ("A1 holds", None), "a2": ("A2 holds", None)}, t["criteria"]
    e.stop()


def test_words_with_a_revision_that_changes_no_criterion_attach_to_none():
    e = _a_part()
    _correct(e, "words beside a revision that changes no criterion")
    assert _asked(e) == {"a1": None, "a2": None}, _asked(e)
    e.stop()


def test_a_criterion_a_revision_adds_on_his_words_carries_them():
    e = _a_part()
    said = "and A3: what was missing, in his words"
    out = TL.TOOLS["edit_criteria"](e, "root.a", [_crit("a1", "A1 holds"), _crit("a2", "A2 holds"), _crit("a3", "A3 holds")],
                                    agent="me", user_said=said)
    e.wait_idle()
    assert not (out or {}).get("refused"), out
    assert _asked(e) == {"a1": None, "a2": None, "a3": said}, _asked(e)
    e.stop()
