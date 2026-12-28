"""The page says what the review left as the door says it: «the review left N thing(s) the goal asks undecided», never «no
check decides» — said of every check, that claim was wrong (review.undecided_count) — and what nothing gates on
(`at_contact`) a line each, his to judge on the result (§8.3)."""
from gfso.core.graph.review import undecided_count
from tests.test_the_pages_moves_as_the_canon_has_them import HERE, run

JS = HERE.parent / "gfso" / "web" / "js"


def test_the_count_is_the_doors_own_words(tmp_path):
    got = run(tmp_path, "const {PLAN} = await import(page('hints.js')); say([PLAN.undecided(1), PLAN.undecided(3)]);")
    assert got == [undecided_count({"undecided_obligations": [{}]}),
                   undecided_count({"undecided_obligations": [{}, {}, {}]})], got


def test_no_page_text_says_no_check_decides_and_the_residue_is_drawn():
    page = "".join(p.read_text(encoding="utf-8") for p in JS.glob("*.js"))
    assert "no check decides yet" not in page and "no pinned check its validation runs decides" not in page
    assert "no check gates" not in page and "found no check that decides: " not in page   # the door claims neither


def test_each_thing_to_judge_is_its_finding_with_the_reviews_words_one_click_away(tmp_path):
    told = "the review found no check that decides «sorts by size»; in the review's words: «a long counter-example»"
    got = run(tmp_path, "const m = await import(page('planning.js'));"
              "say(m.written({goal: 'g', written_at: 0, at_contact: [%r]}, false));" % told)
    assert got and "Yours to judge on the result" in got and "sorts by size" in got and "<details" in got, got
    assert "in the review&#39;s words: «a long counter-example»" in got or "in the review's words: «a long counter-example»" in got, got


def test_the_doors_own_sentence_is_said_where_the_server_sends_it(tmp_path):
    told = "the review left 2 thing(s) the goal asks undecided, 1 of them with no usable answer this round"
    got = run(tmp_path, "const m = await import(page('planning.js'));"
              "say(m.written({goal: 'g', written_at: 0, undecided: 2, undecided_told: %r}, false));" % told)
    assert told in got, got
