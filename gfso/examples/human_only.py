"""Human-only: the whole protocol with ZERO AI — and the gate that makes it honest.

Two humans: the person (`user`) sets his own goal and executes it — a goal he sets for another name is his to
accept, so only his own is self-assigned —, `bob` checks it. A self-assigned root is no seam (§10.3): his verdict is
his own to sign, and a verdict is a check and a signature (§10.2). The engine REFUSES his PASS while it reads no check;
once bob's per-criterion record is on it, the same PASS of his lands — the signature reading another's record (§10.3). The same flow the web UI
drives with the Pass/Fail/Record-verdict buttons."""
import logging

from gfso.examples import no_checker, scratch
from gfso.engine import Engine
from gfso.adapters.storage.sqlite import SqliteStorage
from gfso.adapters.agents.human import HumanAgent
from gfso import tools as T


def main() -> None:
    """Run the demo: the whole protocol with zero AI, including the refusal that makes it honest.

    The load-bearing moment is the engine REFUSING a PASS that reads no check, and landing the same
    signer's PASS once a check is on the record.
    """
    # the refusal is this demo's point and is printed below; the engine's warning of it, in red, read as a failure
    logging.getLogger("gfso").addHandler(logging.NullHandler())
    db = scratch("demo.db")
    store = SqliteStorage(db)
    e = Engine(store, HumanAgent(), llm=None, validate_signals=True, state_timeout=0)
    e.start()
    no_checker(e)

    T.create_task(e, "report", {
        "description": "Quarterly report",
        # Each criterion carries the procedure that decides it (A1, §2) — written with the
        # criterion and before the work, so nobody has to invent one while validating. A check a
        # person performs is a `procedure` in words: what to open and what it must show. A `command`
        # is what the system runs, whoever is appointed to check.
        "criteria": [{"name": "numbers", "description": "figures match the ledger",
                      "check": [{"behaviour": "every figure ties to the ledger export",
                                 "procedure": "open report.pdf beside the Q3 ledger export and compare "
                                              "each total row by row: every row matches, no unexplained "
                                              "difference"}]},
                     {"name": "sent", "description": "mailed to the board",
                      "check": [{"behaviour": "the board received it",
                                 "procedure": "search the sent folder for the board thread: a sent "
                                              "message to the board list with report.pdf"}]}],
    }, assignee="user")

    T.signal(e, "report", "ACCEPT", "user")
    T.signal(e, "report", "DELIVER", "user", result="report.pdf; figures cross-checked; mailed 09:00")

    blocked = T.signal(e, "report", "PASS", "user")
    print("his PASS, no check on record — accepted?", blocked["accepted"], "—", blocked.get("error", "")[:80])

    # Bob says WHAT HE CHECKED, one line per criterion. A verdict is a claim about the world, and
    # the human door asks for the same thing as the machine one — at human grade: a sentence rather
    # than a re-runnable command. With no seam above, this record IS the check his signature reads (§10.3).
    print(T.record_verdict(e, "report", "PASS", reviewer="bob", observed={
        # …and WHICH of the pinned checks he performed and saw hold, by its behaviour. Not a check he
        # had to invent: the contract already said what to do, and he names the one he did.
        "numbers": {"note": "totals tie to the ledger export, row by row",
                    "held": ["every figure ties to the ledger export"]},
        "sent": {"note": "board thread shows it delivered at 09:02",
                 "held": ["the board received it"]}}))
    print("his PASS after bob's record:", T.signal(e, "report", "PASS", "user"))  # his own signature, over bob's check

    print("final:", e.graph.get_state(T.TaskId("report")).name)
    e.stop()
    store.close()   # Windows keeps the .db locked until the connection closes


# Importing a module must not RUN it. Without this guard the script body executed on import,
# so anything that walks the package tree — an IDE indexer, a doc tool, a naive test
# collection, `from gfso.examples.x import y` — ran the example; for the two that spawn
# models that meant real tokens off the reader's account and, for one, an endless loop.
if __name__ == "__main__":
    main()
