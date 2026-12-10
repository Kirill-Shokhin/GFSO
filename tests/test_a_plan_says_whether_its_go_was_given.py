"""The plan last written says whether a go was given on it (`written_plan.given_at`): None until a go on THIS file, set
by it, None again when a new file is written — so the page shows a plan awaiting its go beside a standing graph, and
guesses nothing from times or goal text (ui, 2026-11-19)."""
from __future__ import annotations

from gfso import tools_llm as TL
from tests.test_a_solo_chat_writes_its_own_plan_and_the_person_gives_the_go import ASKED, _filled, no_model  # noqa: F401
from tests.engines import _chat, _engine, its_plan


def test_the_go_marks_its_file_and_a_new_file_starts_unmarked(no_model):
    e = _chat()
    text = _filled(its_plan(e, ASKED)["text"])
    TL.plan(e, plan=text)
    assert TL.written_plan(e.project_name, e)["given_at"] is None
    TL.auto_decompose(e, plan=text, user_said="да, делай")
    assert TL.written_plan(e.project_name, e)["given_at"] is not None
    TL.plan(e, plan=text.replace("prints the line count", "prints the count of lines"))
    assert TL.written_plan(e.project_name, e)["given_at"] is None


def test_the_same_text_handed_in_again_after_its_go_reads_given(no_model):
    e = _chat()
    text = _filled(its_plan(e, ASKED)["text"])
    TL.auto_decompose(e, plan=text, user_said="да, делай")
    TL.plan(e, plan=text)                                      # …re-handed: the go took this text
    assert TL.written_plan(e.project_name, e)["given_at"] is not None


def test_a_file_older_than_the_root_reads_given_with_no_record_of_its_text(no_model):
    """A record written before the go recorded the plan's text (an older engine): the root, made by the go, is younger."""
    e = _chat()
    text = _filled(its_plan(e, ASKED)["text"])
    TL.auto_decompose(e, plan=text, user_said="да, делай")
    e._storage.store_setting(f"heard_on:{TL.ROOT_ID}", "[]")
    assert TL.written_plan(e.project_name, e)["given_at"] is not None
