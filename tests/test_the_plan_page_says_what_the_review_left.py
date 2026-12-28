"""The plan's page says what the review left in the door's own sentences, each saying under its own heading: a bare row was
read as an item of the list above it. What is said is made by the server's own functions, never typed here."""
import json
import re
from html import unescape

from gfso.core.graph.review import at_contact, undecided_count
from gfso.decompose.his_command import told
from tests.test_the_pages_moves_as_the_canon_has_them import HERE, run

OPEN = {"obligation": "sorts by size", "admits": "a listing by name passes"}
SILENT = {"obligation": "prints the total", "rechecked": False}


def sections(tmp_path, **plan):
    """The page's sections of a written plan: heading → its HTML."""
    html = run(tmp_path, "const m = await import(page('planning.js'));"
                         f"say(m.written({json.dumps({'goal': 'g', 'written_at': 0, **plan})}, false));")
    outside = unescape(re.sub(r"<section.*?</section>", "", html, flags=re.S))
    return {unescape(h): unescape(body) for h, body in re.findall(r"<section[^>]*><h3>(.*?)</h3>(.*?)</section>", html, re.S)}, outside


def test_the_undecided_are_said_in_the_doors_sentence_and_only_where_there_are_some(tmp_path):
    left = undecided_count({"undecided_obligations": [OPEN, SILENT]})
    assert "no usable answer" in left
    got, outside = sections(tmp_path, taken_back=["a demand dropped"], undecided=2, undecided_told=left)
    assert left in got["What its review left undecided"] and left not in outside, got
    assert left not in got["What its repair changed or gave up while it was written"]
    got, outside = sections(tmp_path, undecided=0, undecided_told=undecided_count({}))
    assert "What its review left undecided" not in got and "the review left" not in outside, (got, outside)


def test_each_thing_to_judge_is_a_line_with_the_reviews_words_one_click_away(tmp_path):
    whole, silent = at_contact({"residue": [OPEN, SILENT]})["at_contact"]
    got = sections(tmp_path, at_contact=[whole, silent])[0]["Yours to judge on the result"]
    found, words = whole.split("; ", 1)
    fold = re.search(r"<details.*?<summary>(.*?)</summary>(.*?)</details>", got, re.S)
    assert found in fold[1] and words not in fold[1] and words in fold[2], got
    assert silent in got.replace(fold[0], ""), got


def test_the_command_read_as_the_start_stands_under_its_own_heading(tmp_path):
    spec = {"root_criteria": [{"name": "counts", "check": [{"command": "python wc.py a.txt", "expect": "3"}]}]}
    said = told([{"id": "request.1", "starts": [{"start": "python wc.py"}]}], spec)
    assert len(said) == 1
    got, outside = sections(tmp_path, at_contact=["x"], his_command=said, root_criteria=["counts"])
    assert said[0] in got["The command read as the start of the result"] and said[0] not in outside, got
    assert "The command read as the start of the result" not in sections(tmp_path, his_command=[])[0]


def test_a_parts_tally_counts_its_criteria_as_criteria(tmp_path):
    got = sections(tmp_path, parts=[{"id": "a", "name": "A", "criteria": ["one", "two"]}])[0]["It splits into 1 part"]
    assert "criteria" in got and "checks" not in got, got


def test_no_text_of_the_page_says_no_check_decides():
    page = "".join(p.read_text(encoding="utf-8") for p in (HERE.parent / "gfso" / "web" / "js").glob("*.js"))
    for claim in ("no check decides yet", "no pinned check its validation runs decides", "found no check that decides: "):
        assert claim not in page, claim
