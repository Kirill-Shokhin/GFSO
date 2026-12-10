"""A goal authored as one part is a leaf (§3.7), and its contract is the part's: its criteria stand as written; a root
criterion gives each pin it lacks to one of them — the one of its name, else the one quoting its words (`asked`), else
the only one whose words hold its —; any other root criterion stands as written. Unioned by name, the root's criteria «as the goal states» stood beside the part's
concrete ones for the same words — 13 near-duplicates in a small utility's plan (12-09), each read, pinned and validated
twice. Each part criterion stays its own: a failing one names what failed (§7.4)."""
import gfso.decompose as D


def _c(name, asked, description, *commands, **kw):
    return {"name": name, "asked": asked, "description": description,
            "check": [{"behaviour": c, "command": c, "expect": "ok"} for c in commands], **kw}


def _fold(root, part):
    return D._one_part_is_the_whole({"root_criteria": root, "subtasks": [{"id": "only", "criteria": part}],
                                     "mappings": [{"criterion": "x", "child_id": "only"}]})


def test_the_parts_criteria_are_the_contract_and_a_covered_root_criterion_gives_its_pins():
    root = [_c("counts", "how many files of each extension", "as the goal states", "r1"),
            _c("small", "a small utility", "it stays small", "r3")]
    part = [_c("count_lines", "prints how many files of each extension lie here", "one line `ext N`", "p1",
               timeout=30, depends_on="root.x"),
            _c("count_none", "files without an extension", "no extension as `(none)`", "p2")]
    spec = _fold(root, part)
    got = {c["name"]: (c["description"], [p["command"] for p in c["check"]]) for c in spec["root_criteria"]}
    assert got == {"count_lines": ("one line `ext N`", ["p1", "r1"]), "count_none": ("no extension as `(none)`", ["p2"]),
                   "small": ("it stays small", ["r3"])}, got
    assert (spec["root_criteria"][0]["timeout"], spec["root_criteria"][0]["depends_on"]) == (30, "root.x")
    assert spec["subtasks"] == [] and spec["mappings"] == []


def test_a_root_criterion_whose_words_two_part_criteria_hold_stays_its_own():
    """12-09: «Сохранение суммы» was folded into two part criteria — its pin ran twice, its demand had no name."""
    root = [_c("missing", "DIR", "a missing directory exits 2", "r1")]
    part = [_c("lists", "python exts.py DIR prints", "one line per extension", "p1"),
            _c("flat", "files in DIR without subdirectories", "subdirectories are not entered", "p2")]
    got = {c["name"]: [p["command"] for p in c["check"]] for c in _fold(root, part)["root_criteria"]}
    assert got == {"lists": ["p1"], "flat": ["p2"], "missing": ["r1"]}, got


def test_a_root_criterion_of_a_parts_name_is_that_criterion():
    spec = _fold([_c("counts", "other words", "as the goal states", "r1")], [_c("counts", "words", "concrete", "p1")])
    assert [(c["name"], c["description"], [p["command"] for p in c["check"]]) for c in spec["root_criteria"]] == [
        ("counts", "concrete", ["p1", "r1"])]


#: the 12-09 plan (data/plans/cae5583f4d68.gfso) as authored: its first 7 criteria the root's, the next 6 its one part's
EXTS = [
    ("Аргумент-каталог", "python exts.py КАТАЛОГ печатает"),
    ("Подсчёт по расширениям", "печатает, сколько файлов с каждым расширением лежит в этом каталоге"),
    ("Без подкаталогов", "в этом каталоге без подкаталогов"),
    ("Самые частые сверху", "самые частые сверху"),
    ("Равенство по алфавиту", "при равенстве по алфавиту"),
    ("Файлы без расширения отдельной строкой", "файлы без расширения считает отдельной строкой"),
    ("Сохранение суммы", "сколько файлов с каждым расширением лежит в этом каталоге"),
    ("Аргумент и каталог", "python exts.py КАТАЛОГ печатает"),
    ("Только непосредственные записи", "сколько файлов с каждым расширением лежит в этом каталоге без подкаталогов"),
    ("Правило расширения", "файлы без расширения считает отдельной строкой"),
    ("Вывод: формат, экранирование, кодировка, поток", "печатает, сколько файлов с каждым расширением лежит в этом каталоге"),
    ("Порядок строк", "самые частые сверху, при равенстве по алфавиту"),
    ("Пути и симлинк верхнего уровня", "python exts.py КАТАЛОГ"),
]


def test_the_12_09_plan_is_its_parts_contract():
    crit = lambda n, a: {"name": n, "asked": a, "description": n, "check": [{"behaviour": n, "command": n, "expect": "ok"}]}
    root, part = [crit(*c) for c in EXTS[:7]], [crit(*c) for c in EXTS[7:]]
    got = _fold(root, part)["root_criteria"]
    names = [c["name"] for c in got]
    assert names[:6] == [n for n, _ in EXTS[7:]] and len(set(names)) == len(names), names
    assert all(c["description"] == c["name"] for c in got), "a criterion merged with another's words"
    assert {p["command"] for c in got for p in c["check"]} == {n for n, _ in EXTS}, "a pin was lost"
    pins = [p["command"] for c in got for p in c["check"]]
    assert len(pins) == len(set(pins)), "a pin in two criteria, or twice in one"
    assert all(c["check"][0]["command"] == c["name"] for c in got[:6]), "a part criterion lost its own pin first"
