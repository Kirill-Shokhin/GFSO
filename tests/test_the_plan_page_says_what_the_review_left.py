"""The plan's page says what the review left in the door's own sentences, each saying under its own heading: a bare row was
read as an item of the list above it. What is said is made by the server's own functions, never typed here."""
import json
import re
from html import unescape
from types import SimpleNamespace

from gfso.core.graph.review import at_contact, undecided_count, undecided_named
from gfso.decompose import PinsOnTheBase
from gfso.decompose.his_command import told
from gfso.tools_llm import _told_of_the_plan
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
    assert left in got["What the goal asks that its review left undecided"] and left not in outside, got
    assert left not in got["What its repair changed or gave up while it was written"]
    got, outside = sections(tmp_path, undecided=0, undecided_told=undecided_count({}))
    assert "What the goal asks that its review left undecided" not in got and "the review left" not in outside, (got, outside)


def test_each_undecided_thing_is_named_under_the_count(tmp_path):
    rec = {"undecided_obligations": [OPEN, SILENT]}
    whole, silent = undecided_named(rec)
    got = sections(tmp_path, undecided=2, undecided_told=undecided_count(rec), undecided_named=[whole, silent])[0]["What the goal asks that its review left undecided"]
    found, words = whole.split("; ", 1)
    fold = re.search(r"<details.*?<summary>(.*?)</summary>(.*?)</details>", got, re.S)
    assert found in fold[1] and words not in fold[1] and words in fold[2] and silent in got.replace(fold[0], ""), got
    assert got.index(undecided_count(rec)) < got.index(found), got
    assert fold[1].startswith("<span>"), "a bare long text wraps under its triangle: only a span shares the row (.cp-more)"


def test_what_the_door_raises_before_the_go_stands_on_the_page_each_under_its_own_heading(tmp_path):
    heads = {"cannot_run": "Checks whose text bash refuses", "beyond": "Criteria the request does not ask for",
             "not_run": "Its checks were not run before the go"}
    lines = {k: [f"{k} says what it is", f"{k} names one"] for k in heads}
    got, outside = sections(tmp_path, root_criteria=["c"], **lines)
    assert all(x in got[heads[k]] and x not in outside for k in heads for x in lines[k]), got
    # …the page reads the very keys the server sends, and draws nothing of an empty one
    empty = _told_of_the_plan({"review": {}, "spec": {}, "goal": "g"})
    assert set(empty) == set(heads), empty
    assert not set(heads.values()) & set(sections(tmp_path, **{k: [] for k in heads})[0])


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


def test_a_refused_plan_is_never_said_to_be_open_to_the_go(tmp_path):
    """Under «The go refuses it» the page still said «the go may still be given» and offered the go in its last line."""
    why, gap = "build's probes cannot pass", "[insufficient] roundtrip — the header alone is written"
    got, outside = sections(tmp_path, refused_by_the_go=[why], open=[gap])
    assert why in got["The go refuses it as it stands"], got
    page = " ".join([*got, *got.values(), outside])
    assert "may still be given" not in page and "A note or the go" not in page and "The go is refused as it stands" in outside, page
    got, outside = sections(tmp_path, refused_by_the_go=[], open=[gap])
    head = next(h for h in got if "may still be given" in h)
    assert "the header alone is written" in got[head] and "A note or the go" in outside, (got, outside)


def test_a_plan_not_read_whole_is_said_to_be_held_from_the_go(tmp_path):
    """A go on it will be held, and the page offered it in its last line and over the open criteria."""
    gap, told, head = "[insufficient] roundtrip — the header alone is written", "In its review, a reading of the plan gave no answer that could be read; a note on the plan has it read again.", "a go on it will be held"
    got, outside = sections(tmp_path, refused_by_the_go=[], open=[gap], unread_told=told)
    page = " ".join([*got, *got.values(), outside])
    assert told in next(got[h] for h in got if head in h) and told not in outside, got
    assert "may still be given" not in page and "A note or the go" not in page, page
    assert "A go on it will be held on that; a note on the plan, which has it read again, is given in the client" in outside, outside
    got, outside = sections(tmp_path, refused_by_the_go=["why"], unread_told=told)
    assert "why" in list(got.values())[0] and told in list(got.values())[1] and "The go is refused as it stands; a note is" in outside, (got, outside)
    assert not any(head in h for h in sections(tmp_path, unread_told="")[0])


def test_a_check_bash_refuses_is_named_with_its_text_and_bashs_words_one_click_away(tmp_path):
    row = PinsOnTheBase._refused("root", SimpleNamespace(name="counts"), SimpleNamespace(command="python -c '"), "unexpected EOF")
    got = sections(tmp_path, cannot_run=["bash refuses the text of 1 pinned check(s)", row])[0]["Checks whose text bash refuses"]
    fold = re.search(r"<summary>(.*?)</summary>(.*?)</details>", got, re.S)
    assert "criterion counts" in fold[1] and "python -c" not in fold[1] and "unexpected EOF" in fold[2] and "python -c" in fold[2], got


def test_a_long_list_shows_its_first_few_and_the_rest_behind_one_fold(tmp_path):
    rows = [f"reason {i}." for i in range(23)]
    got = sections(tmp_path, refused_by_the_go=rows)[0]["The go refuses it as it stands"]
    seen, rest = got.split("<details", 1)
    assert all(r in seen for r in rows[:5]) and all(r in rest and r not in seen for r in rows[5:]) and "18 more" in rest, got
    assert "<details" not in sections(tmp_path, refused_by_the_go=rows[:6])[0]["The go refuses it as it stands"]


def test_a_long_goal_shows_its_first_lines_and_leaves_the_refusal_in_sight(tmp_path):
    rows = [f"rule {i}." for i in range(200)]
    _, outside = sections(tmp_path, goal="\n".join(rows), refused_by_the_go=["why"])
    shown, rest = outside.split("<details", 1)
    assert "rule 7." in shown and "rule 8." not in shown and "rule 8." in rest and "rule 199." in rest, outside[:900]
    assert "<details" not in sections(tmp_path, goal="\n".join(rows[:12]))[1]


def test_no_text_of_the_page_says_no_check_decides():
    page = "".join(p.read_text(encoding="utf-8") for p in (HERE.parent / "gfso" / "web" / "js").glob("*.js"))
    for claim in ("no check decides yet", "no pinned check its validation runs decides", "found no check that decides: "):
        assert claim not in page, claim
