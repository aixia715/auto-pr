import os
import re
from auto_pr import shell
from auto_pr.models import Repo

_GITHUB_RE = re.compile(r"github\.com[:/]([^/]+)/(.+?)(?:\.git)?$")


def parse_github_remote(url: str) -> str | None:
    if not url:
        return None
    m = _GITHUB_RE.search(url.strip())
    if not m:
        return None
    return f"{m.group(1)}/{m.group(2)}"


def _default_branch(path: str) -> str:
    res = shell.run(
        ["git", "-C", path, "symbolic-ref", "refs/remotes/origin/HEAD"]
    )
    if res.returncode == 0 and res.stdout.strip():
        # refs/remotes/origin/main -> main
        return res.stdout.strip().rsplit("/", 1)[-1]
    return "main"


def discover_repos(scan_root: str) -> list[Repo]:
    repos: list[Repo] = []
    for name in sorted(os.listdir(scan_root)):
        path = os.path.join(scan_root, name)
        if not os.path.isdir(path):
            continue
        is_git = shell.run(
            ["git", "-C", path, "rev-parse", "--is-inside-work-tree"]
        )
        if is_git.returncode != 0 or is_git.stdout.strip() != "true":
            continue
        remote = shell.run(["git", "-C", path, "remote", "get-url", "origin"])
        owner_repo = parse_github_remote(remote.stdout) if remote.returncode == 0 else None
        if not owner_repo:
            continue
        repos.append(
            Repo(
                name=name,
                path=path,
                owner_repo=owner_repo,
                default_branch=_default_branch(path),
            )
        )
    return repos
