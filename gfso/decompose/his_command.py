"""The command the person's words start the result by, and the plan's checks — compared by their letters alone.

What he asked is read once, with the rest of his words (`critic.runner._words_round`): each start here is a copy of his own
text. Whether a check types it is a comparison of two texts, so nothing here reads what a command means, and nothing here
takes a word out of a check: a misread start can add a check or be told, never weaken one (§9.6)."""
from __future__ import annotations

import re

from gfso.core.types import Probe
from gfso.critic.runner import act_of


def names(text: str, name: str) -> bool:
    """Does `text` name `name` whole (`b` is not named by «CHECK-1b», nor `node app.js` by `node app.json`)?"""
    return re.search(rf"(?<![\w.-]){re.escape(name)}(?![\w-])", text) is not None


def _texts(spec: dict) -> list[str]:
    """Of each check of `spec`, its command and the files it brings, blanks collapsed."""
    crits = [*(spec.get("root_criteria") or ()), *(c for k in spec.get("subtasks") or () for c in k.get("criteria") or ())]
    return [" ".join(" ".join([p.command, *(x for f in p.inputs for x in f)]).split())
            for c in crits for p in map(Probe.of, c.get("check") or ())]


def typed(spec: dict, start: str) -> bool:
    """Does any check of `spec` hold `start` in its command or files?"""
    return any(names(t, start) for t in _texts(spec))


def given(starts: list[str]) -> str:
    """What the plan's author is given of `starts` beside the goal's obligations, before a check is written; '' of none."""
    return ("# THE COMMAND THE RESULT IS STARTED BY\n"
            f"The person's words start it as {'; as '.join(f'`{s}`' for s in starts)}. EVERY check that starts the result "
            "types this command, letter for letter, real arguments in the place of any placeholder, and no other launcher in "
            "its stead. An option or a version that the person's words or the check's own criterion need stays in the check "
            "that needs it.") if starts else ""


def ask(start: str) -> str:
    """The one thing asked of the author of a draft that types `start` in no check: a check added, none changed."""
    return (f"the person's words start the result as `{start}`, and no check has it in its command or files. Add ONE check: "
            f"take a criterion with a check that starts the result by another launcher, and re-emit that criterion with its "
            f"checks as they stand and one more — a copy of that check, its `expect`, `exact` and `inputs` the same, in whose "
            f"command `{start}` stands in place of the words that start the result there. Change nothing else")


def only_the_start_is_new(new: dict, old: dict, start: str) -> bool:
    """Is the check `new` the check `old` with the launcher of `start` in place of its own, wherever the rest of `start`
    follows it, and all else the same — what it runs over, expects and prints? One that drops an option, runs elsewhere
    or writes the start in a comment is another check, and nothing says that a correct result passes it."""
    a, b = Probe.of(old), Probe.of(new)
    was, now = a.command.strip(), b.command.strip()
    rest = r"[ \t]+".join(map(re.escape, start.split()[1:]))
    return bool(rest) and was != now and (a.expect, a.exact, a.inputs) == (b.expect, b.exact, b.inputs) and now == re.sub(
        rf"(?<![\w./-])[\w./][\w./+-]*[ \t]+{rest}(?![\w./-])", lambda _: start, was)


def told(sentences, spec: dict, last_note: str = "") -> list[str]:
    """What is said of each start the reading `sentences` of the person's words holds — its request's, and those of the
    last note on the plan (`last_note`, its id): that it was read there, and how many checks of `spec` have it. Always, and
    nothing of what the plan did with it: so it is true of a start read wrongly, which it shows, and of one a later note
    corrects, whose round writes what the note asks."""
    texts, out = _texts(spec), {}
    for s in sentences or ():
        act, of = act_of({"sentence": s["id"]}), s["id"].rpartition(".")[0]
        whose = {"note": "a note", "go": "their words at the go"}.get(act, "the request")
        for x in s.get("starts") or () if act != "note" or of == last_note else ():
            start = x["start"]
            file = re.split(r"[\\/]", start.split()[-1])[-1]
            has = sum(names(t, start) for t in texts)
            others = sum(names(t, file) and not names(t, start) for t in texts)
            out.setdefault(start, f"`{start}` was read in {whose} as the command that starts the result; {has} of the plan's "
                                  f"{len(texts)} checks {'has' if has == 1 else 'have'} it in command or files"
                           + (f", {others} {'check names' if others == 1 else 'checks name'} `{file}` without it" if others else "")
                           + "." + (f" The plan's author was not given it: {x['withheld']}." if x.get("withheld") else ""))
    return list(out.values())
