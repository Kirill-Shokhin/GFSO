"""A delivered change names the criterion of the taken node it serves: its executor names them at its DELIVER
(`serves`), a commit may name its own by a `Serves: <criterion>` trailer, and the node's issuer and its validator are
shown what it names beside the delivery, as its executor's words — never refused (§12.16 (ii)), and never turned into a
verdict that some commit serves nothing: which commits of a tree several nodes share are one node's is not decidable
from a range. The coherence study (12-05): a delivery said how each criterion is met, but nothing carried which
criterion its change was for over the seam."""
import gfso.tools_llm as TL
import gfso.validate as VAL
from gfso.tools import task_read
from gfso.past import its_criterion
from tests.test_a_chat_delivery_is_the_tree_it_handed_in import _git, _in_chat, _repo, _take
from tests.test_the_validator_reads_what_the_delivery_changed import _Hears


def _commit(repo, path: str, text: str, message: str) -> str:
    (repo / path).write_text(text)
    _git(repo, "add", path)
    _git(repo, "-c", "user.name=u", "-c", "user.email=u@x", "commit", "-q", "-m", message)
    return _git(repo, "rev-parse", "HEAD")


def _delivered(tmp_path, **named):
    """root (criterion `f`) taken in the person's tree; three commits — one naming `f` by its trailer, one naming
    nothing, one naming `g`, a criterion of another node in the same tree — delivered, `named` its DELIVER's words."""
    repo = _repo(tmp_path)
    e = _in_chat(tmp_path, repo)
    _take(e, repo)
    own = _commit(repo, "f.txt", "v1\n", "write f\n\nServes: f")
    bare = _commit(repo, "tidy.txt", "x\n", "tidy the helpers")
    other = _commit(repo, "g.txt", "y\n", "add g\n\nServes: g")
    out = TL.TOOLS["signal"](e, "root", "DELIVER", "user", result="f.txt written", self_validation="PASS", **named)
    e.wait_idle()
    return e, out, own, bare, other


def test_the_delivery_is_accepted_and_its_reader_sees_what_its_executor_names(tmp_path):
    e, out, own, bare, other = _delivered(tmp_path, serves=["f"])
    assert out.get("accepted"), f"naming its criteria refused the delivery: {out}"
    said = TL.TOOLS["get_task"](e, "root").get("serves")
    assert task_read(e, "root").get("serves") == said, "the page's door reads what the agents' door reads"
    assert said == {"commit": other, "serves": ["f"],
                    "commits": [{"commit": own, "subject": "write f", "serves": ["f"]}]}, said
    e.stop()


def test_the_issuer_is_shown_its_words_and_no_commit_is_accused(tmp_path):
    e, _, own, bare, other = _delivered(tmp_path, serves=["f"])
    steps = [s for s in TL.next_steps(e, actor="user")["steps"] if s["task_id"] == "root"]
    said = " ".join(str(s.get("serves", "")) for s in steps)
    assert "the executor says it serves: f" in said and own[:12] in said, said
    assert bare[:12] not in said and other[:12] not in said, said
    assert not any(k.startswith("outside_the_contract") for s in steps for k in s), steps
    e.stop()


def test_the_validator_is_handed_its_words_as_its_claim(tmp_path):
    e, _, own, bare, other = _delivered(tmp_path, serves=["f"])
    VAL.validate_result(e, "root", _llm=(llm := _Hears()))
    e.stop()
    assert llm.packets, "no validator was started"
    part = llm.packets[0].split("What the executor says this delivery serves")
    assert len(part) == 2, "the packet does not carry what the executor names"
    said = part[1].split("##")[0]
    assert "the executor says it serves: f" in said and "write f" in said, said
    assert "tidy the helpers" not in said and "add g" not in said, said
    assert "serve no criterion" not in llm.packets[0] and "where to probe" not in said, said


def test_a_trailer_naming_the_node_credits_that_nodes_criterion_alone(tmp_path):
    """`Serves: <node>/<criterion>` names whose criterion it is: in a tree two nodes share, a criterion of one plain name
    at both credited each the other's commits; the node named takes them, another node's of that name does not."""
    repo = _repo(tmp_path)
    e = _in_chat(tmp_path, repo)
    _take(e, repo)
    own = _commit(repo, "f.txt", "v1\n", "write f\n\nServes: root/f")
    _commit(repo, "h.txt", "y\n", "another node's f\n\nServes: root.other/f")
    TL.TOOLS["signal"](e, "root", "DELIVER", "user", result="f.txt written", self_validation="PASS", serves=["f"])
    e.wait_idle()
    said = TL.TOOLS["get_task"](e, "root").get("serves")
    e.stop()
    assert said["commits"] == [{"commit": own, "subject": "write f", "serves": ["f"]}], said


def test_a_bare_criterion_name_with_a_slash_is_that_criterion():
    """A criterion's own name may hold `/` (`cli/help`): a bare `Serves:` naming it credits it, as before `<node>/` existed;
    `<node>/<criterion>` still reads the node."""
    assert its_criterion("cli/help", "root.a", {"cli/help"}) == "cli/help"
    assert its_criterion("a/cli/help", "root.a", {"cli/help"}) == "cli/help"
    assert its_criterion("b/cli/help", "root.a", {"cli/help"}) is None
