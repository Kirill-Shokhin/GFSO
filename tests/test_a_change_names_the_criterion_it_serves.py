"""A delivered change names the criterion of the taken node it serves; a change naming none is reported to the node's
issuer with the delivery and to its validator as where to probe, never refused (§12.16 (ii)). The coherence study
(12-05): an agent drifts into work no criterion of its taken node asks for, and work outside every taken node leaves no
event in the graph (§15.1); a delivery said how each criterion is met, but nothing tied a change to one. A commit names
it by a `Serves: <criterion>` trailer; a name the node's contract does not hold names none."""
import gfso.tools_llm as TL
import gfso.validate as VAL
from tests.test_a_chat_delivery_is_the_tree_it_handed_in import _git, _in_chat, _repo, _take
from tests.test_the_validator_reads_what_the_delivery_changed import _Hears


def _commit(repo, path: str, text: str, message: str) -> str:
    (repo / path).write_text(text)
    _git(repo, "add", path)
    _git(repo, "-c", "user.name=u", "-c", "user.email=u@x", "commit", "-q", "-m", message)
    return _git(repo, "rev-parse", "HEAD")


def _delivered(tmp_path):
    """root (criterion `f`) taken in the person's tree; three commits — one serving `f`, one naming nothing, one naming
    a criterion the node does not hold — delivered."""
    repo = _repo(tmp_path)
    e = _in_chat(tmp_path, repo)
    _take(e, repo)
    named = _commit(repo, "f.txt", "v1\n", "write f\n\nServes: f")
    bare = _commit(repo, "tidy.txt", "x\n", "tidy the helpers")
    stray = _commit(repo, "g.txt", "y\n", "add g\n\nServes: g")
    out = TL.TOOLS["signal"](e, "root", "DELIVER", "user", result="f.txt written", self_validation="PASS")
    e.wait_idle()
    return e, out, named, bare, stray


def test_the_delivery_is_accepted_and_its_reader_sees_what_each_change_serves(tmp_path):
    e, out, named, bare, stray = _delivered(tmp_path)
    assert out.get("accepted"), f"a change naming no criterion refused the delivery: {out}"
    t = TL.TOOLS["get_task"](e, "root")
    assert "changes" in t, f"the delivered node serves no change-to-criterion map to its issuer: {sorted(t)}"
    serves = {c["commit"]: c.get("serves") for c in t["changes"]}
    assert serves == {named: "f", bare: None, stray: None}, serves
    e.stop()


def test_the_issuer_is_told_of_a_change_that_serves_no_criterion(tmp_path):
    e, _, named, bare, stray = _delivered(tmp_path)
    steps = [s for s in TL.next_steps(e, actor="user")["steps"] if s["task_id"] == "root"]
    said = " ".join(str(s.get("directive", "")) + " " + str(s.get("outside_the_contract", "")) for s in steps)
    assert bare[:12] in said and stray[:12] in said and named[:12] not in said, said
    e.stop()


def test_the_validator_is_handed_them_as_where_to_probe(tmp_path):
    e, _, named, bare, stray = _delivered(tmp_path)
    VAL.validate_result(e, "root", _llm=(llm := _Hears()))
    e.stop()
    assert llm.packets, "no validator was started"
    part = llm.packets[0].split("serve no criterion")
    assert len(part) == 2, "the packet does not name the changes that serve no criterion"
    assert "tidy the helpers" in part[1] and "add g" in part[1] and "write f" not in part[1].split("##")[0], part[1]
