"""The command the person's words start the result by, as the plan's author is given it: a copy of his own text, read once with
the rest of his words (`critic.runner._words_round`)."""
from __future__ import annotations


def given(starts: list[str]) -> str:
    """What the plan's author is given of `starts` beside the goal's obligations, before a check is written; '' of none."""
    return ("# THE COMMAND THE RESULT IS STARTED BY\n"
            f"The person's words start it as {'; as '.join(f'`{s}`' for s in starts)}. EVERY check that starts the result "
            "types this command, letter for letter, real arguments in the place of any placeholder, and no other launcher in "
            "its stead. An option or a version that the person's words or the check's own criterion need stays in the check "
            "that needs it.") if starts else ""
