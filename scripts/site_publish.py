"""Fast-forward the screener without ever republishing the independent research desk."""
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from scripts.verify_public_build import verify

BRANCH = "refs/heads/gh-pages"
DESK = "research-progress"
OWNED = {"assets", "data", "index.html"}


def _git(repo, *args, env=None, data=None):
    return subprocess.run(["git", "-C", str(repo), *args], input=data, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, check=True, timeout=120, env=env).stdout


def _tree(repo, ref):
    items = {}
    for line in _git(repo, "ls-tree", "-z", ref).split(b"\0"):
        if line:
            name = line.split(b"\t", 1)[1].decode()
            items[name] = line
    return items


def _head(repo):
    _git(repo, "fetch", "--no-tags", "--depth=2", "origin", BRANCH)
    return _git(repo, "rev-parse", "--verify", "FETCH_HEAD^{commit}").decode().strip()


def _bundle(repo, dist):
    """Stage an empty temporary index, never the checked-out sources or a desk snapshot."""
    if not dist.is_dir() or dist.is_symlink():
        raise ValueError("Missing public build")
    if {p.name for p in dist.iterdir()}-OWNED-{DESK}:
        raise ValueError("Unexpected output in web root")
    for name in OWNED:
        folder = dist/name
        for item in [folder, *folder.rglob("*")]:
            if item.is_symlink() or item.name.startswith(".") or not (item.is_dir() or item.is_file()):
                raise ValueError("Unsafe generated file")
    gitdir = _git(repo,"rev-parse","--absolute-git-dir").decode().strip()
    with TemporaryDirectory() as tmp:
        env = dict(os.environ, GIT_INDEX_FILE=str(Path(tmp).absolute()/"index"),
                   GIT_DIR=gitdir, GIT_WORK_TREE=str(dist.absolute()))
        _git(dist,"read-tree","--empty",env=env)
        _git(dist,"-c","core.autocrlf=false","add","--force","--",*sorted(OWNED),env=env)
        tree = _git(dist,"write-tree",env=env).decode().strip()
    bundle = _tree(repo,tree)
    if set(bundle)!=OWNED or not all(bundle[k].startswith(b"040000 tree ") for k in ("assets","data")):
        raise ValueError("Incomplete bundle")
    return bundle


def _push(repo, commit):
    # No force. If another writer won, re-read its tree and compare ownership first.
    _git(repo,"push","origin",commit+":"+BRANCH)


def publish(repo, pinned, dist, *, push=_push):
    verify(dist)
    bundle = _bundle(repo,dist)
    prior = _tree(pinned,"HEAD")
    if not OWNED.issubset(prior) or ".nojekyll" not in prior or DESK not in prior:
        raise ValueError("Incomplete pinned site")
    source = _git(repo,"rev-parse","HEAD").decode().strip()
    actor = os.environ.get("GITHUB_ACTOR","github-actions[bot]")
    env = dict(os.environ, GIT_AUTHOR_NAME=actor, GIT_AUTHOR_EMAIL=actor+"@users.noreply.github.com",
               GIT_COMMITTER_NAME=actor, GIT_COMMITTER_EMAIL=actor+"@users.noreply.github.com")
    attempted = None
    for attempt in range(3):
        head = _head(repo)
        current = _tree(repo,head)
        if (not current.get(DESK,b"").startswith(b"040000 tree ")
                or int(_git(repo,"cat-file","-s",head+":"+DESK+"/progress.json"))<1):
            raise ValueError("Missing independent research publication")
        if attempted == head:
            return head
        if {k:v for k,v in prior.items() if k!=DESK}!={k:v for k,v in current.items() if k!=DESK}:
            raise ValueError("Screener changed after restore. Keep the new publication and rebuild.")
        expected = {**current,**bundle}
        if expected==current:
            print("No changes to the published site")
            return head
        tree = _git(repo,"mktree","-z", data=b"\0".join(expected.values())+b"\0").decode().strip()
        if _tree(repo,tree)!=expected:
            raise ValueError("Unexpected publication tree")
        commit = _git(repo,"commit-tree",tree,"-p",head,"-m","deploy: "+source,env=env).decode().strip()
        try:
            push(repo,commit)
        except (subprocess.CalledProcessError,subprocess.TimeoutExpired):
            attempted = commit
            if attempt==2 and _head(repo)!=commit:
                raise RuntimeError("Failed fast-forward. Keep existing gh-pages and retry.") from None
            if attempt<2:
                continue
        print("Published",commit,"with research tree",current[DESK].split()[2].decode())
        return commit


if __name__=="__main__":
    if os.environ.get("GITHUB_ACTIONS")!="true" or os.environ.get("GITHUB_REF")!="refs/heads/main":
        raise SystemExit("Use the existing main branch publication workflow")
    publish(Path.cwd(), Path(".published"), Path("portfolio-board/dist"))
