"""Nothing of the host is mounted into a project's container: its base too stands in the project's volume — the user's
HEAD imported at the root's start by the user's own git (a bundle), cloned inside under no config or hook of theirs,
checked out LF — and the root's accepted result lands back in their repository as the branch `gfso/<project>/accepted`,
by `git fetch` of a bundle alone: their working tree and their branches untouched (the author, 2026-10-28: «изоляция
значит изоляция … бесшовно и одинаково в любой системе»; measured: Docker Desktop's host file sharing threw I/O errors
for 35 min on bind mounts, and a row died). `in_chat` work, done on the host, is carried in to its validator and its parts' work carried back out as branches."""
import json
import subprocess
import time
from datetime import datetime
from types import SimpleNamespace

import pytest
from pathlib import Path

import gfso.adapters.execution as E
import gfso.adapters.hostrepo as H
import gfso.adapters.worktrees as W
import gfso.store as ST
from gfso.runtime import ProjectRegistry
from gfso.tools import TOOLS
import gfso.tools_llm as TL
import gfso.workspaces as WS
import gfso.executions as X
from gfso.adapters.execution import ContainerExecution
from gfso.adapters.snapshots import snapshot
from gfso.core.types import PlaceUnavailable, State
from tests.support import make_engine
from tests.test_a_session_holds_only_its_own_place import IMAGE, _docker
import gfso.validate as VAL

live = pytest.mark.skipif(not _docker(), reason=f"needs docker and {IMAGE}")


def _git(cwd, *args) -> str:
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=cwd, check=True,
                          capture_output=True, text=True).stdout.strip()


def _inside(x, *args) -> str:
    """git over the base in the volume, as the system runs it (`W.git`)."""
    r = W.git(x.base, *args, execution=x)
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


@pytest.fixture
def user(tmp_path):
    """The user's repository on the host: CRLF checkout, a hook of theirs, a node branch left from before the base
    moved in, an `accepted` of an earlier root, and work of theirs not committed."""
    (base := tmp_path / "w" / "ws").mkdir(parents=True)
    _git(base, "init", "-q", "-b", "main")
    _git(base, "config", "core.autocrlf", "true")
    (base / "f.txt").write_bytes(b"one\r\ntwo\r\n")
    _git(base, "add", "f.txt")
    _git(base, "commit", "-qm", "base")
    _git(base, "branch", "gfso/p/old")
    _git(base, "branch", "gfso/p/accepted")
    (base / ".git" / "hooks" / "post-checkout").write_text("#!/bin/sh\ntouch HOOK-RAN\n")
    (base / ".git" / "info" / "exclude").write_bytes(b"*.log\n")
    (base / "mine.txt").write_text("the user's, not committed\n")
    return base


@pytest.fixture
def x(tmp_path, user, monkeypatch):
    monkeypatch.setattr(E, "_SESSIONS", {})
    monkeypatch.setattr(E, "_STARTED", {})
    record: dict = {}
    x = ContainerExecution(f"t{time.time_ns()}", IMAGE, None, str(tmp_path / "state"), str(user), "p")
    x.volume.record, x.volume.root = (record.get, record.__setitem__), lambda: "root@1"
    yield x
    x.stop()
    x.volume.remove()


def _imported(x) -> dict:
    return json.loads(x.volume.record[0]("volume:imported"))


def _mounts(container: str) -> list:
    got = subprocess.run(["docker", "inspect", "-f", "{{json .HostConfig.Mounts}}", container], capture_output=True,
                         text=True)
    return json.loads(got.stdout)


@live
def test_live_a_root_imports_the_users_head_lf_without_their_config_or_hooks_and_nodes_clone_from_it(x, user):
    head = _git(user, "rev-parse", "HEAD")
    a = x.own / "a"
    assert W.ensure(x.base, a, "gfso/p/a", x.base, execution=x), "a node's clone, made from the base in the volume"
    assert _imported(x) == {**_imported(x), "for": "root@1", "commit": head}, "the record: which root, which commit"
    assert x.files.read_bytes(str(x.base / "f.txt")) == b"one\ntwo\n", "checked out LF"
    assert x.files.read_bytes(str(a / "f.txt")) == b"one\ntwo\n"
    assert not x.files.exists(str(x.base / "mine.txt")), "the HEAD, not the user's uncommitted work"
    assert "autocrlf" not in _inside(x, "config", "--local", "--list")
    assert not x.files.exists(str(x.base / ".git" / "hooks" / "post-checkout"))
    assert not x.files.exists(str(x.base / "HOOK-RAN")) and not (user / "HOOK-RAN").exists()
    assert x.files.read_bytes(str(x.base / ".git" / "info" / "exclude")) == b"*.log\n"
    branches = _inside(x, "for-each-ref", "--format=%(refname:short)", "refs/heads/").split()
    assert "gfso/p/old" in branches and "gfso/p/accepted" not in branches, \
        "the project's node branches left from before come in; an earlier root's accepted does not"
    W.commit_all(x.base, a, "work", "user", x, branch="gfso/p/a")
    assert _inside(x, "rev-parse", "gfso/p/a") == W.head(a, x), "a delivery taken back into the base in the volume"
    assert x.session(str(a)).run(["git", "fsck", "--connectivity-only"], cwd=str(a), timeout=120).returncode == 0
    for c in [x.container, x.session(str(a)).container, x.session(str(x.base)).container]:
        assert [m for m in _mounts(c) if m["Type"] == "bind"] == [], f"{c}: nothing of the host"
    assert any(m.get("VolumeOptions", {}).get("Subpath") == ".gfso-base" for m in _mounts(x.container))


def _engine(x, *roots):
    """A project as `root_created` and `land_accepted` read it: its roots, its record, its log; its execution `x`."""
    said, tasks, kept = [], list(roots), []
    e = SimpleNamespace(graph=SimpleNamespace(setting=x.volume.record[0], store_setting=x.volume.record[1],
                                              get_task=lambda i: next((t for t in tasks + kept if t.id == i), None)),
                        project_name="p", all_tasks=lambda: tasks, tasks=tasks, kept=kept,
                        emit_info=lambda who, text: said.append(text), said=said, accepted=[None, None])
    # …(tree, commit), as the engine answers: a landing reads the accepted delivery by its commit id
    e.accepted_delivery, e.accepted_repository = (lambda task_id: tuple(e.accepted)), (lambda task_id: None)
    x.volume.root, x.volume.said = (lambda: X.root_key(e)), (lambda text: said.append(text))
    return e


def _root(name="root", state=State.EXECUTING):
    return SimpleNamespace(id=name, parent_id=None, state=state, created_at=datetime.now())


def _joined(x) -> str:
    """A part joined into the base by the root's work, in the volume — its commit."""
    x.session(str(x.base)).run(["sh", "-c", "echo joined > joined.txt"], cwd=str(x.base), timeout=120)
    _inside(x, "add", "joined.txt")
    _inside(x, "commit", "-qm", "a part joined")
    return _inside(x, "rev-parse", "HEAD")


@live
def test_live_the_import_is_the_roots_and_no_start_ever_imports_over_it(x, user, monkeypatch):
    """The critic's case: the project's first start comes before its root (`auto_decompose` reads places first); the
    root adopts that import; a restart in mid-root — a switch turned, Docker restarted — imports nothing."""
    monkeypatch.setattr(WS, "execution_of", lambda engine, agents=None: x)
    e = _engine(x)
    x.run(["true"], cwd=str(x.base), timeout=120).check_returncode()
    first = _imported(x)
    assert first["for"] is None and first["commit"] == _git(user, "rev-parse", "HEAD")
    joined = _joined(x)
    _git(user, "commit", "-q", "--allow-empty", "-m", "the user moved on")
    _git(user, "branch", "-f", "gfso/p/old")
    e.tasks.append(root := _root())
    x.stop()                                 # …a start before the root's own act ran: still nothing imported
    assert _inside(x, "rev-parse", "HEAD") == joined, "a start never imports over a record"
    WS.root_created(e, None, root)
    assert _imported(x) == {**first, "for": X.root_key(e)}, "adopted, not imported again"
    for _ in range(2):
        x.stop()
        assert _inside(x, "rev-parse", "HEAD") == joined, "a restart re-imports nothing over the root's work"
    assert _imported(x)["for"] == X.root_key(e)


@live
def test_live_a_new_root_imports_again_unless_the_earlier_one_still_works_there(x, user, monkeypatch):
    monkeypatch.setattr(WS, "execution_of", lambda engine, agents=None: x)
    e = _engine(x, old := _root("old"))
    x.run(["true"], cwd=str(x.base), timeout=120).check_returncode()
    joined, kept = _joined(x), _inside(x, "rev-parse", "gfso/p/old")
    W.git(x.base, "branch", "-f", "gfso/p/old", joined, execution=x).check_returncode()
    _git(user, "commit", "-q", "--allow-empty", "-m", "the user moved on")
    e.tasks[:] = [new := _root("new")]
    e.kept.append(old)                                   # …the earlier root still stands, working
    WS.root_created(e, None, new)
    assert _inside(x, "rev-parse", "HEAD") == joined and "still works there" in e.said[-1]
    old.state = State.DONE
    WS.root_created(e, None, new)
    assert _inside(x, "rev-parse", "HEAD") == _git(user, "rev-parse", "HEAD"), "a new root starts from the user's HEAD"
    assert _inside(x, "rev-parse", "gfso/p/old") == joined != kept, "a branch standing in the volume is never overwritten"
    assert _imported(x)["for"] == X.root_key(e)


def test_a_base_that_is_no_repositorys_top_is_never_carried_in(tmp_path):
    """Its whole live tree went into the volume, ignored files and `.env` with it, and the plan's reader carried them to the
    provider and the contract, while every session over it was refused (critic, ran): the import refuses by the same cause."""
    (repo := tmp_path / "repo").mkdir()
    _git(repo, "init", "-q")
    (repo / "a.txt").write_text("committed")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "c")
    for base in ((repo / "ws"), (tmp_path / "plain")):
        base.mkdir()
        (base / ".env").write_text("TOKEN=SECRET")
        out = tmp_path / f"out-{base.name}"
        out.mkdir()
        with pytest.raises(PlaceUnavailable, match="not the top of a git repository"):
            H.carried_in(base, "p", out)
        assert not (out / "in.tar").exists() or b"SECRET" not in (out / "in.tar").read_bytes()


@live
def test_live_the_import_says_what_of_the_users_did_not_come_in(tmp_path, monkeypatch):
    monkeypatch.setattr(E, "_SESSIONS", {})
    monkeypatch.setattr(E, "_STARTED", {})
    (src := tmp_path / "subsrc").mkdir()
    _git(src, "init", "-q")
    _git(src, "commit", "-q", "--allow-empty", "-m", "s")
    (base := tmp_path / "w" / "ws").mkdir(parents=True)
    _git(base, "init", "-q", "-b", "main")
    (base / ".gitattributes").write_bytes(b"*.bin filter=lfs diff=lfs merge=lfs -text\n")
    _git(base, "add", ".gitattributes")
    _git(base, "-c", "protocol.file.allow=always", "submodule", "add", "-q", str(src), "sub")
    _git(base, "commit", "-qm", "base")
    (base / "mine.txt").write_text("not committed\n")
    record: dict = {}
    x = ContainerExecution(f"t{time.time_ns()}", IMAGE, None, str(tmp_path / "state"), str(base), "p")
    x.volume.record = (record.get, record.__setitem__)
    e = _engine(x)
    try:
        x.run(["true"], cwd=str(x.base), timeout=120).check_returncode()
        text = next(t for t in e.said if "imported" in t)
        assert _git(base, "rev-parse", "HEAD")[:12] in text
        assert "1 changed or untracked files of" in text and "commit them and start again" in text
        assert "1 submodules of" in text and "stand empty in the agents' copy" in text
        assert "Git LFS" not in text, "attributes naming LFS, and no LFS file: nothing to say"
        assert x.files.listdir(str(x.base / "sub")) == []
        # …a gitlink the agent moved to a commit of its choosing: landing never fetches the submodule's remote
        _git(base / "sub", "remote", "set-url", "origin", str(tmp_path / "no-such-remote"))
        W.git(x.base, "update-index", "--cacheinfo", f"160000,{'1' * 40},sub", execution=x).check_returncode()
        _inside(x, "commit", "-qm", "moved the submodule")
        monkeypatch.setattr(WS, "execution_of", lambda engine, agents=None: x)
        assert WS.land_accepted(e, None, SimpleNamespace(id="root")) is None, e.said
        assert _git(base, "rev-parse", "gfso/p/accepted") == _inside(x, "rev-parse", "HEAD")
        assert json.loads(e.graph.setting(WS.LANDED)) == {"branch": "gfso/p/accepted", "sha": _inside(x, "rev-parse", "HEAD"),
                                                          "path": str(base)}, "the page reads where the result lies"
    finally:
        x.stop()
        x.volume.remove()


@live
def test_live_landing_refuses_the_accepted_branch_checked_out_in_a_linked_worktree(x, user, monkeypatch, tmp_path):
    monkeypatch.setattr(WS, "execution_of", lambda engine, agents=None: x)
    e = _engine(x)
    x.run(["true"], cwd=str(x.base), timeout=120).check_returncode()
    _joined(x)
    _git(user, "worktree", "add", "-q", str(tmp_path / "linked"), "gfso/p/accepted")
    before = _git(user, "rev-parse", "gfso/p/accepted")
    assert "is checked out there" in WS.land_accepted(e, None, SimpleNamespace(id="root"))
    assert _git(user, "rev-parse", "gfso/p/accepted") == before


@live
def test_live_a_lost_volume_under_the_import_record_is_the_place_down_never_imported_again(x):
    x.run(["true"], cwd=str(x.base), timeout=120).check_returncode()
    x.stop()
    subprocess.run(["docker", "volume", "rm", "-f", x.volume.name], capture_output=True, check=True)
    with pytest.raises(PlaceUnavailable, match="is gone"):
        x.run(["true"], cwd=str(x.base), timeout=120)
    assert subprocess.run(["docker", "volume", "inspect", x.volume.name], capture_output=True).returncode != 0


@live
def test_live_a_roots_pass_lands_on_the_accepted_branch_and_the_users_tree_and_branches_stay(x, user, monkeypatch):
    main, status = _git(user, "rev-parse", "main"), _git(user, "status", "--porcelain")
    x.session(str(x.base)).run(["sh", "-c", "echo between > b.txt && git add b.txt && "
                                            "git -c user.name=g -c user.email=g@g commit -qm between && "
                                            "echo accepted > a.txt && git add a.txt && "
                                            "git -c user.name=g -c user.email=g@g commit -qm accepted"],
                               cwd=str(x.base), timeout=120).check_returncode()
    accepted = _inside(x, "rev-parse", "HEAD")
    monkeypatch.setattr(WS, "execution_of", lambda engine, agents=None: x)
    e = _engine(x)
    # …the PASS accepted another tree than the base's HEAD holds now (a leftover moved it): nothing lands (critic)
    e.accepted[:] = _inside(x, "rev-parse", "HEAD~1^{tree}"), accepted
    stood = subprocess.run(["git", "rev-parse", "--verify", "-q", "gfso/p/accepted"], cwd=user, capture_output=True,
                           text=True).stdout
    assert "not the" in WS.land_accepted(e, None, SimpleNamespace(id="root"))
    assert subprocess.run(["git", "rev-parse", "--verify", "-q", "gfso/p/accepted"], cwd=user, capture_output=True,
                          text=True).stdout == stood != accepted + "\n", "nothing landed"
    e.accepted[0] = _inside(x, "rev-parse", "HEAD^{tree}")
    assert WS.land_accepted(e, None, SimpleNamespace(id="root")) is None, e.said
    assert _git(user, "rev-parse", "gfso/p/accepted") == accepted and accepted[:12] in e.said[0]
    assert _git(user, "show", "gfso/p/accepted:a.txt") == "accepted"
    assert _git(user, "rev-parse", "main") == main and _git(user, "status", "--porcelain") == status, \
        "the user's branch and working tree as they were"
    assert (user / "mine.txt").read_text() == "the user's, not committed\n" and not (user / "a.txt").exists()
    x.volume.record[1]("volume:imported", json.dumps({**_imported(x), "commit": _inside(x, "rev-parse", "HEAD~1")}))
    _git(user, "branch", "-f", "gfso/p/accepted", "main")
    _git(user, "checkout", "-q", "gfso/p/accepted")
    assert "is checked out there" in WS.land_accepted(e, None, SimpleNamespace(id="root"))
    _git(user, "checkout", "-q", "main")
    _git(user, "reflog", "expire", "--expire=now", "--all")
    _git(user, "gc", "-q", "--prune=now")
    assert subprocess.run(["git", "cat-file", "-e", accepted], cwd=user).returncode != 0
    assert WS.land_accepted(e, None, SimpleNamespace(id="root")) is None, \
        "a bundle over a commit the user's repository lacks is carried whole"
    assert _git(user, "rev-parse", "gfso/p/accepted") == accepted
    out = x.parent.parent / "out"
    E.export_places("p", {**{k: x.volume.record[0](k) for k in ("volume:places", "volume:state")},
                          "volume:base": str(x.base), "volume:image": IMAGE}, str(out))
    heads = subprocess.run(["git", "bundle", "list-heads", str(out / "p" / "gfso-refs.bundle")], capture_output=True,
                           text=True, cwd=user).stdout
    assert accepted in heads and "refs/heads/gfso/p/old" in heads, "the export carries the base's branches"
    assert (out / "p" / ".gfso-base" / "a.txt").read_text() == "accepted\n"


@live
@live
def test_live_a_root_reopened_lands_its_new_tree_on_the_accepted_branch_and_the_users_main_stays(x, user, monkeypatch):
    main, status = _git(user, "rev-parse", "main"), _git(user, "status", "--porcelain")
    monkeypatch.setattr(WS, "execution_of", lambda engine, agents=None: x)
    e, root = _engine(x), SimpleNamespace(id="root")
    first = _joined(x)
    e.accepted[:] = _inside(x, "rev-parse", "HEAD^{tree}"), first
    assert WS.land_accepted(e, None, root) is None, e.said
    assert _git(user, "rev-parse", "gfso/p/accepted") == first
    x.session(str(x.base)).run(["sh", "-c", "echo late > late.txt && git add late.txt && "
                                            "git -c user.name=g -c user.email=g@g commit -qm 'its second delivery'"],
                               cwd=str(x.base), timeout=120).check_returncode()
    second = _inside(x, "rev-parse", "HEAD")
    e.accepted[:] = _inside(x, "rev-parse", "HEAD^{tree}"), second
    assert WS.land_accepted(e, None, root) is None, e.said
    assert second != first and _git(user, "rev-parse", "gfso/p/accepted") == second
    assert _git(user, "rev-parse", "gfso/p/accepted^{tree}") == e.accepted[0], "the new tree, as its PASS accepted it"
    assert _git(user, "show", "gfso/p/accepted:late.txt") == "late"
    assert _git(user, "rev-parse", "main") == main and _git(user, "status", "--porcelain") == status, \
        "the user's branch and working tree as they were"
    assert not (user / "late.txt").exists()


@live
def test_live_a_project_from_before_keeps_its_clones_once_its_base_moves_in(tmp_path, monkeypatch):
    """A live project whose places stood on the host (copied in) or already in the volume, its base still the host's
    (no import record), restarted: its base imported with its node branches, every clone reading through it."""
    monkeypatch.setattr(E, "_SESSIONS", {})
    monkeypatch.setattr(E, "_STARTED", {})
    (base := tmp_path / "w" / "ws").mkdir(parents=True)
    _git(base, "init", "-q", "-b", "main")
    (base / "f.txt").write_text("base\n")
    _git(base, "add", "f.txt")
    _git(base, "commit", "-qm", "base")
    (a := tmp_path / "w" / ".gfso-nodes-ws" / "p" / "a").mkdir(parents=True)  # …a clone as the host made it before
    _git(a, "init", "-q")
    (a / ".git" / "objects" / "info" / "alternates").write_bytes(b"../../../../../ws/.git/objects\n")
    _git(a, "checkout", "-q", "-b", "gfso/p/a", _git(base, "rev-parse", "HEAD"))
    (a / "w.txt").write_text("work\n")
    _git(a, "add", "w.txt")
    _git(a, "commit", "-qm", "work")
    _git(base, "fetch", "-q", str(a), "gfso/p/a:gfso/p/a")
    record: dict = {}
    x = ContainerExecution(f"t{time.time_ns()}", IMAGE, None, str(tmp_path / "state"), str(base), "p")
    x.volume.record = (record.get, record.__setitem__)
    clone = x.own / "a"
    try:
        for again in (False, True):
            if again:            # …the shape of a volume made before the base moved in: records, no base in it
                x.stop()
                del record["volume:imported"]
                x.volume._one_shot(IMAGE, ["--mount", f"type=volume,src={x.volume.name},dst=/to"],
                                   ["rm -rf /to/.gfso-base"], "drop").check_returncode()
            r = x.session(str(clone)).run(["git", "fsck", "--connectivity-only"], cwd=str(clone), timeout=120)
            assert r.returncode == 0, r.stderr
            assert _inside(x, "rev-parse", "gfso/p/a") == W.head(clone, x), "its branch in the base, as before"
            assert not W.ensure(x.base, clone, "gfso/p/a", x.base, execution=x), "its place reused as it stands"
            assert W.merge(x.base, x.base, "gfso/p/a", "join", execution=x) is None
            assert x.files.read_bytes(str(x.base / "w.txt")) == b"work\n"
    finally:
        x.stop()
        x.volume.remove()


def test_in_chat_is_admitted_under_a_container_execution(monkeypatch):
    """The user's own agent works on the host; its delivery is recorded there and taken into the base its validator copies
    (`store.admit`), its parts' joined work lands back as a branch (`workspaces._to_the_chat`) — so neither the mode
    nor a role's execution is refused for it any more (it was, while nothing carried a chat's work to its validator)."""
    e = make_engine()
    monkeypatch.setattr(TL, "declaring_role", lambda engine, agents=None: {"execution": "e3-linux"})
    assert "e3-linux" not in str(TL.mode_staffing(e, "solo", "in_chat").get("missing"))


def test_the_host_takes_only_a_bundle(tmp_path, monkeypatch):
    """The bytes come out of a temp the base's sessions write; handed anything else, the host's git opened a repository
    named inside it, a network path too (critic over a99ea34). No git runs on what is no bundle."""
    ran = []
    monkeypatch.setattr(E.G, "run", lambda *a, **kw: ran.append(a) or subprocess.CompletedProcess(a, 0, "", ""))
    assert "no git bundle" in H.fetched(tmp_path, b"//attacker/share/repo\n")
    assert ran == []
    assert H.fetched(tmp_path, b"# v2 git bundle\nabc HEAD\n\nPACK") == "" and ran


def test_a_commit_left_without_its_blobs_is_fetched_again_never_landed(tmp_path, monkeypatch):
    """A fetch that failed leaves the commit and its tree in the user's store without their blobs; a landing retried
    on them found the commit and set the branch to what no checkout reads (critic over e59b9d5, run)."""
    env = {"GIT_AUTHOR_NAME": "a", "GIT_AUTHOR_EMAIL": "a@a", "GIT_COMMITTER_NAME": "a", "GIT_COMMITTER_EMAIL": "a@a",
           "GIT_AUTHOR_DATE": "2026-01-01T00:00:00Z", "GIT_COMMITTER_DATE": "2026-01-01T00:00:00Z"}
    g = lambda repo, *a, **kw: subprocess.run(["git", "-C", str(repo), *a], capture_output=True, text=True,
                                              env=E.G.env(env, plain=True), **kw)
    full, user = tmp_path / "full", tmp_path / "user"
    for r in (full, user):
        g(tmp_path, "init", "-q", "-b", "main", str(r))
    (full / "a.txt").write_text("the content\n")
    g(full, "add", "a.txt")
    sha = g(full, "commit-tree", g(full, "write-tree").stdout.strip(), "-m", "c").stdout.strip()
    g(full, "update-ref", "HEAD", sha)
    (user / "u.txt").write_text("u\n")
    g(user, "add", "u.txt")
    g(user, "commit", "-qm", "u")
    blob = g(full, "rev-parse", "HEAD:a.txt").stdout.strip()            # …the commit planted, its blob not
    tree = subprocess.run(["git", "-C", str(user), "mktree", "--missing"], capture_output=True,   # …bytes: a text
                          input=f"100644 blob {blob}\ta.txt\n".encode()).stdout.decode().strip()  # stdin ends in CRLF
    assert g(user, "commit-tree", tree, "-m", "c").stdout.strip() == sha
    bundle = g(full, "bundle", "create", str(tmp_path / "b"), "HEAD")
    monkeypatch.setattr(W, "git", lambda *a, **kw: subprocess.CompletedProcess(a, 0, sha + "\n", ""))
    monkeypatch.setattr(W, "_bundled", lambda *a: ((tmp_path / "b").read_bytes(), "HEAD"))  # …the ref it was made under
    g(user, "update-ref", "refs/heads/gfso/q/accepted", sha)          # …as the old landing left one: a ref on it
    with pytest.raises(OSError, match="could not be fetched"):        # git's own fetch trusts that ref: refused,
        W.land(user, "refs/heads/gfso/p/accepted", None, None, tree)  # never said landed
    assert g(user, "rev-parse", "--verify", "-q", "gfso/p/accepted").returncode != 0
    g(user, "update-ref", "-d", "refs/heads/gfso/q/accepted")
    assert bundle.returncode == 0 and W.land(user, "refs/heads/gfso/p/accepted", None, None, tree) == sha
    assert g(user, "rev-list", "--objects", "--missing=error", "gfso/p/accepted").returncode == 0, "landed whole"
    assert g(user, "cat-file", "blob", f"{sha}:a.txt").stdout == "the content\n"


def test_a_bundle_whose_objects_git_would_not_accept_is_refused_on_the_host(tmp_path):
    """The accepted work's bundle is made where an agent writes, and the user's git parses it on the host: every object
    it carries is checked as git takes it — a malformed one is refused, never stored in the user's repository."""
    def g(d, *a, data=None):
        return subprocess.run(["git", "-C", str(d), *a], capture_output=True, input=data, check=True).stdout.decode().strip()
    src, base = tmp_path / "src", tmp_path / "base"
    for d in (src, base):
        d.mkdir()
        g(d, "init", "-q")
    tree = g(src, "write-tree")
    bad = g(src, "hash-object", "-t", "commit", "-w", "--literally", "--stdin",
            data=f"tree {tree}\nauthor no-email-here 0 +0000\ncommitter x <x@y> 0 +0000\n\nbad\n".encode())
    (src / ".git" / "refs" / "heads" / "main").write_bytes(f"{bad}\n".encode())      # …as an agent's own git would lay it
    g(src, "symbolic-ref", "HEAD", "refs/heads/main")
    g(src, "bundle", "create", str(tmp_path / "b.bundle"), "HEAD")
    said = H.fetched(base, (tmp_path / "b.bundle").read_bytes())
    assert "missingEmail" in said and subprocess.run(["git", "-C", str(base), "cat-file", "-e", bad]).returncode, said


def test_the_graph_says_where_the_result_lies(tmp_path, monkeypatch):
    """What the page reads: nothing before the landing, the record after it."""
    monkeypatch.setenv("GFSO_HOME", str(tmp_path)); monkeypatch.setenv("GFSO_DATA_DIR", str(tmp_path))
    e = ProjectRegistry(default_storage="sqlite", default_llm="stub", seed=False).engine("default")
    assert TOOLS["get_graph"](e)["landed"] is None
    e.graph.store_setting(WS.LANDED, json.dumps({"branch": "gfso/p/accepted", "sha": "a" * 40, "path": "/r"}))
    assert TOOLS["get_graph"](e)["landed"]["branch"] == "gfso/p/accepted"


@live
def test_live_a_chats_delivery_is_taken_in_its_parts_land_back_and_its_pass_names_it(x, user, monkeypatch, tmp_path):
    """in_chat under a container execution (IN_CHAT_MODE §0.1): the chat's delivery, recorded in the user's repository,
    is taken into the base its validator copies; the parts joined in the volume land back as a branch for the chat to merge;
    the root's PASS names the chat's own commit `accepted` — the user's branch, index and tree untouched throughout."""
    monkeypatch.setattr(WS, "execution_of", lambda engine, agents=None: x)
    monkeypatch.setattr(WS, "performer", lambda engine, agents, party: (None, None))
    e = _engine(x)
    main, status = _git(user, "rev-parse", "main"), _git(user, "status", "--porcelain")
    joined = _joined(x)
    assert WS._to_the_chat(e, None, SimpleNamespace(id="root", assignee="user"), x) is None, e.said
    assert _git(user, "rev-parse", "gfso/p/joined/root") == joined and "git merge gfso/p/joined/root" in e.said[-1]
    # …a part whose join a conflict refused lands as its own branch, the one the whole is told to merge (critic)
    assert WS._to_the_chat(e, None, SimpleNamespace(id="root", assignee="user"), x, joined, "gfso/p/part") is None
    assert _git(user, "rev-parse", "gfso/p/part") == joined and "did not join" in e.said[-1]
    _git(user, "checkout", "-q", "-b", "chat")
    (user / "c.txt").write_text("the chat's\n")
    _git(user, "add", "c.txt")
    _git(user, "commit", "-qm", "the chat's work")
    tree, commit, left = W.read_head(user)
    # …the fixture's hook runs where git runs a hook with no exec bit (Windows), not on Linux (red on CI's live leg)
    assert set(left) == {"mine.txt", *(["HOOK-RAN"] if (user / "HOOK-RAN").exists() else [])}, \
        "only what is committed is delivered; the rest is named"
    status = _git(user, "status", "--porcelain")          # …the fixture's hook ran on this test's own checkout
    ST.admit(e, x, commit, user)
    ST.keep(e, x, commit, user, user).join(600)
    store = ST._where(e, x)[0]
    assert W.git(store, "rev-parse", ST.KEEP + commit, execution=x).stdout.strip() == commit, "not kept in the store"
    assert _inside(x, "rev-parse", "HEAD") == joined, "the base moved"
    x.files.mkdir(str(round_ := x.own / ".gfso-scratch-ws" / "root_1"))
    with snapshot(ST.held(e, x, commit), Path(VAL._own_place(str(round_), 0, x)) / "delivery", x,
                  delivered=(tree, commit, "")) as at:
        assert x.files.read_bytes(str(Path(at) / "c.txt")) == b"the chat's\n"
    e.accepted_delivery, e.accepted_repository = (lambda task_id: (tree, commit)), (lambda task_id: str(user))
    assert WS.land_accepted(e, None, SimpleNamespace(id="root")) is None, e.said
    assert _git(user, "rev-parse", "gfso/p/accepted") == commit
    assert _git(user, "rev-parse", "main") == main and _git(user, "status", "--porcelain") == status
    _git(user, "checkout", "-q", "gfso/p/accepted")
    assert "is checked out there" in WS.land_accepted(e, None, SimpleNamespace(id="root")), "moved under a worktree"
    _git(user, "checkout", "-q", "main")


@live
def test_live_a_chats_delivery_before_any_session_brings_the_place_up(x, user, monkeypatch):
    """Solo in_chat in a container project: the chat delivers before any session of the project started a container,
    and its admission met a volume not made yet (live inchat-live-1113-200443) — it brings the place up, the base
    imported."""
    monkeypatch.setattr(WS, "execution_of", lambda engine, agents=None: x)
    _git(user, "add", "mine.txt")
    _git(user, "commit", "-qm", "the chat's work")
    tree, commit, _ = W.read_head(user)
    ST.keep(e := _engine(x), x, commit, user, user).join(600)
    assert W.git(ST._where(e, x)[0], "cat-file", "-t", commit, execution=x).stdout.strip() == "commit", \
        "the validator finds the delivery in the project's store"

