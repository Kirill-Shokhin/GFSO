"""A BLOCK held by an open question above is a wait on that question, not its issuer's RESOLVE_BLOCK.

BLOCKED's owner is the issuer, his moves RESOLVE_BLOCK, re-ASSIGN and CANCEL (Inv-8, §12.13); no state leaves its owner
only dishonest moves (Inv-4's reading, clause 3, §12.9). Where an internal node's executor — its own issuer (§10.3) —
BLOCKs it naming in his reason an ancestor that stands CHALLENGED or BLOCKED on another party's answer (§11.3), the
blocker is that question: a RESOLVE_BLOCK would say gone what is not. So the frontier names the wait — the ancestor, and
whose move answers it — with the issuer's own moves that stay open, and the stop hook, reading the frontier, holds no one
on it. On a public seam the issuer answers as ever; a BLOCK naming no such ancestor, an ancestor's question answered, or
one owed by the same party leaves the RESOLVE step his.

CONTROLS (run): `Engine.asked_above` returning [] — (a), (b) and (c) go red; its ancestor-state condition dropped
— (d) does; its internal-node condition dropped — (e) does; its other-party condition dropped — (f) does; `cites` out
of it — (g) does; `cites` reading a one-word id unquoted (`names`) — (h) does; the chain clause dropped — (i) does; the nodes beside out of it — (j) does; (i) also pins the party named at a chain's end; (l) a
descendant's id citing its ancestor; (m) the walk reading each node once; (p) one frontier read settling
each node's wait and each party once (its memo off — red).
"""
from __future__ import annotations

import pytest

import gfso.tools as T
from gfso import hold as H
from gfso.core.types import TaskId
from tests.support import criterion
from tests.test_the_mode_decides_who_holds_what import _admit, _engine, _kid

R, A, X = "r", "r.a", "r.a.x"


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    monkeypatch.setenv("GFSO_AGENTS_PATH", str(tmp_path / "agents.json"))
    monkeypatch.setenv("GFSO_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("GFSO_L2_GATE", "0")


def _held(x_holder="me", above=R, how="CHALLENGE", about=f"'{R}'", chain=False, beside=False, other_blocks=False,
          rb_blocks=False):
    """The person's goal `r`, held by `me`; its part `r.a` and that part's `r.a.x`, both issued by `me` — `r.a.x` held by
    `x_holder`; then `me` puts a question on `above` (`how`: CHALLENGE or BLOCK) and `x_holder` BLOCKs `r.a.x` naming
    `about`."""
    e = _engine()
    T.TOOLS["create_task"](e, R, {"description": "the goal", "criteria": [criterion("g", "G holds")]}, assignee="me")
    e.wait_idle()
    assert T.signal(e, R, "ACCEPT", "me")["accepted"]
    _admit(e, R, {**_kid(A, ["g"], criterion("a1", "A holds")), "assignee": "me"},
           *([{**_kid("r.b", ["g"], criterion("b1", "B holds")), "assignee": "other"}] if beside else []))
    if beside:    # …a part beside `r.a`, issued by `other` and held by `me`, CHALLENGED on `other`'s answer
        assert T.signal(e, "r.b", "ACCEPT", "other")["accepted"]
        _admit(e, "r.b", {**_kid("r.b.y", ["b1"], criterion("y1", "Y holds")), "assignee": "me"},
               {**_kid("r.b.z", ["b1"], criterion("z1", "Z holds")), "assignee": "other"})
        assert T.signal(e, "r.b.y", "ACCEPT", "me")["accepted"]
        assert T.signal(e, "r.b.z", "ACCEPT", "other")["accepted"]
        assert T.signal(e, "r.b.y", "CHALLENGE", "me", reason="its contract asks a choice that is other's")["accepted"]
    assert T.signal(e, A, "ACCEPT", "me")["accepted"]
    _admit(e, A, {**_kid(X, ["a1"], criterion("x1", "X holds")), "assignee": x_holder})
    assert T.signal(e, X, "ACCEPT", x_holder)["accepted"]
    out = T.signal(e, above, how, "me", reason="its split rests on a choice that is not mine to make") if how else None
    assert out is None or out["accepted"], out
    if chain:     # …`r.a` BLOCKed by its own executor on the question standing on `r`
        assert T.signal(e, A, "BLOCK", "me", reason=f"its split waits on the question on '{R}'")["accepted"]
    assert T.signal(e, X, "BLOCK", x_holder, reason=f"what remains can only be done by a re-admission of {about}'s "
                                                    f"split, which stands on an open question")["accepted"]
    if other_blocks:    # …`other`, its own issuer on `r.b.z`, BLOCKs it naming `r.a.x` back
        assert T.signal(e, "r.b.z", "BLOCK", "other", reason=f"waits on {X}")["accepted"]
    if rb_blocks:       # …`other`, holding `r.b` that `me` issued, BLOCKs it across that seam naming the person's `r`
        assert T.signal(e, "r.b", "BLOCK", "other", reason=f"waits on the question on '{R}'")["accepted"]
    e.wait_idle()
    return e


def _frontier(e, me="me"):
    return T._mark_mine(e, e.next_steps(), me=me)


def _steps_on_x(e, me="me"):
    return [s for s in _frontier(e, me).get("steps") or () if s.get("task_id") == X]


def _resolve_stays(e, me="me"):
    steps = _steps_on_x(e, me)
    assert steps and "RESOLVE_BLOCK" in steps[0]["directive"] and steps[0]["mine"], steps


def test_a_the_issuer_is_not_asked_to_resolve_and_the_stop_hook_holds_no_one_on_it():
    e = _held()
    assert e.graph.get_state(TaskId(X)).name == "BLOCKED" and e.graph.get_state(TaskId(R)).name == "CHALLENGED"
    assert _steps_on_x(e) == [], _steps_on_x(e)
    assert not [s for s in H.own_moves(_frontier(e)) if s.get("task_id") == X]


def test_b_the_wait_names_the_question_above_whose_move_it_is_and_his_own_moves():
    w = [w for w in _frontier(_held()).get("waiting") or () if w.get("task_id") == X]
    assert len(w) == 1, _frontier(_held())
    w = w[0]
    assert w["kind"] == "blocker" and w["waits_on"] == [R], w
    assert "user" in w["why"] and "CHALLENGED" in w["why"], w
    assert "Nothing holds him on the wait" in w["opens_with"] and "CANCEL" in w["opens_with"], w
    assert "RESOLVE_BLOCK(external=true)" in w["opens_with"], w     # …his RESOLVE stays offered, never hidden


def test_c_a_blocked_ancestor_owed_by_another_holds_it_too():
    """`r` BLOCKED by `me`, its answer the person's: the same wait."""
    e = _held(how="BLOCK")
    assert e.graph.get_state(TaskId(R)).name == "BLOCKED"
    assert _steps_on_x(e) == [] and [w for w in _frontier(e)["waiting"] if w["task_id"] == X]


def test_d_once_the_question_above_is_answered_the_resolve_step_comes_back():
    e = _held()
    assert T.signal(e, R, "REJECT_CHALLENGE", "user", justification="the contract stands")["accepted"]
    e.wait_idle()
    _resolve_stays(e)


def test_e_on_a_public_seam_the_issuer_still_answers():
    """`r.a.x` held by another: its BLOCK is a report across a seam, and its issuer answers it (§10.3, §11.3)."""
    _resolve_stays(_held(x_holder="other"))


def test_f_a_question_above_owed_by_the_same_party_leaves_the_resolve_his():
    """`r.a` BLOCKED by `me`: its answer is `me`'s own as its issuer — the wait would be on himself."""
    _resolve_stays(_held(above=A, how="BLOCK", about=A))


def test_g_a_block_naming_no_open_question_above_leaves_the_resolve():
    """`r` CHALLENGED, but the BLOCK names something else."""
    _resolve_stays(_held(about="the vendor's build"))


def test_h_a_one_word_ancestor_is_cited_only_quoted():
    """A root named `r` is not cited by the word «r» in prose — «the root cause» on a root named `root` (critic, 12-09)."""
    _resolve_stays(_held(about=R))


def test_i_a_chain_of_blocks_on_a_question_above_is_a_wait_all_the_way():
    """`r.a` BLOCKed by `me` on `r`'s question, `r.a.x` BLOCKed by `me` naming `r.a`: both wait on the person."""
    e = _held(about=A, chain=True)
    assert e.graph.get_state(TaskId(A)).name == "BLOCKED"
    assert _steps_on_x(e) == [], _steps_on_x(e)
    w = [w for w in _frontier(e)["waiting"] if w["task_id"] == X]
    assert w and w[0]["waits_on"] == [A], w                  # …once, though it is an ancestor named by its whole id
    assert "whose answer is user's" in w[0]["why"] and "me's" not in w[0]["why"], w   # …the party at the chain's end


def test_j_a_direction_beside_named_by_its_whole_id_holds_it_too():
    """The motive's own BLOCK named two directions, one of them beside the ancestor: its question holds as one above."""
    e = _held(how=None, about="r.b.y", beside=True)
    assert _steps_on_x(e) == [], _steps_on_x(e)
    w = [w for w in _frontier(e)["waiting"] if w["task_id"] == X]
    assert w and w[0]["waits_on"] == ["r.b.y"], w


def test_k_two_blocks_naming_each_other_end():
    """`r.a` and `r.a.x` BLOCKed by `me`, each naming the other: the read ends, the RESOLVE his."""
    e = _held(how=None, about=A)
    assert T.signal(e, A, "BLOCK", "me", reason=f"waits on {X}")["accepted"]
    e.wait_idle()
    _resolve_stays(e)


def test_l_a_descendant_s_id_does_not_cite_its_ancestor():
    """«r.a.x.y» in a reason names no `r.a`: only the whole id cites a node."""
    _resolve_stays(_held(how="BLOCK", above=A, about="r.a.zz"))


def _naming_each_other(monkeypatch, n: int) -> int:
    """`n` parts BLOCKed by `me`, each naming all the others; the node logs one frontier read reads, every RESOLVE step
    present — none of them waits on anyone."""
    e = _held(how=None, about="the vendor's build")
    ids = [f"{A}.p{i}" for i in range(n)]
    _admit(e, A, *({**_kid(i, ["a1"], criterion(f"c{k}", "P holds")), "assignee": "me"} for k, i in enumerate(ids)))
    for i in ids:
        assert T.signal(e, i, "ACCEPT", "me")["accepted"]
    for i in ids:
        assert T.signal(e, i, "BLOCK", "me", reason="waits on " + ", ".join(j for j in ids if j != i))["accepted"]
    e.wait_idle()
    reads, log = [0], e.audit_log
    monkeypatch.setattr(e, "audit_log", lambda tid, *a, **k: (reads.__setitem__(0, reads[0] + 1), log(tid, *a, **k))[1])
    steps = _frontier(e)["steps"]
    assert all(any(s["task_id"] == i and "RESOLVE_BLOCK" in s["directive"] for s in steps) for i in ids), steps
    return reads[0]


def test_m_blocks_naming_each_other_are_read_each_once(monkeypatch):
    """Eight parts BLOCKed by `me`, each naming all the others: one frontier reads each node's log a bounded number of
    times — a walk per path grew factorially (8 such nodes: 767 210 reads, 5 s a stop; critic, 12-09)."""
    assert (reads := _naming_each_other(monkeypatch, 8)) < 2000, reads


def test_p_a_read_grows_no_faster_than_the_blocks_times_their_citations(monkeypatch):
    """Thirty parts each naming all the others: a walk per cited node per BLOCK re-read every log on its way — ~N³
    reads a frontier (30: 26 135, 2.9 s a stop; critic, 12-09). One read settles each node's wait once: its log read a
    bounded number of times, far under the BLOCKs times their citations (30 · 29) — a memo kept per question, not per
    read, still reads ~that (905)."""
    assert (reads := _naming_each_other(monkeypatch, 30)) <= 2 * 30, reads


def test_n_two_parties_blocking_on_each_other_wait_on_no_one():
    """`r.a.x` (`me`'s) BLOCKed naming `r.b.z`, `r.b.z` (`other`'s, its own issuer) BLOCKed naming `r.a.x`: neither
    waits on the other — both RESOLVE steps stay (critic, 12-09: each was pointed at the other, both hidden)."""
    e = _held(how=None, about="r.b.z", beside=True, other_blocks=True)
    _resolve_stays(e)
    assert any(s["task_id"] == "r.b.z" and "RESOLVE_BLOCK" in s["directive"] for s in _frontier(e, "other")["steps"])


def test_o_a_block_across_a_seam_below_leaves_the_answer_his():
    """`r.b`, issued by `me` and held by `other`, BLOCKed by `other` naming `'r'` (CHALLENGED on the person): the
    question `r.a.x`'s BLOCK names is `me`'s to answer as `r.b`'s issuer — his RESOLVE stays."""
    e = _held(how="CHALLENGE", about="r.b", beside=True, rb_blocks=True)
    _resolve_stays(e)
