import json
import re
from auto_pr import shell
from auto_pr.models import Issue

TRIED_LABEL = "auto-pr-tried"


def list_open_issues(owner_repo: str) -> list[Issue]:
    res = shell.run([
        "gh", "issue", "list", "-R", owner_repo, "--state", "open",
        "--limit", "100", "--json", "number,title,body,labels",
    ])
    if res.returncode != 0 or not res.stdout.strip():
        return []
    data = json.loads(res.stdout)
    issues = []
    for it in data:
        labels = [lbl["name"] for lbl in it.get("labels", [])]
        issues.append(Issue(
            number=it["number"],
            title=it.get("title", ""),
            body=it.get("body") or "",
            labels=labels,
        ))
    return issues


def ensure_label(owner_repo: str, label: str = TRIED_LABEL) -> None:
    # 已存在时 gh 返回非 0,忽略即可。
    shell.run([
        "gh", "label", "create", label, "-R", owner_repo,
        "--color", "BFD4F2", "--description", "auto-pr attempted this issue",
    ])


def find_open_pr_for_issue(owner_repo: str, number: int) -> str | None:
    res = shell.run([
        "gh", "pr", "list", "-R", owner_repo, "--state", "open",
        "--search", f"{number} in:body", "--json", "url,body",
    ])
    if res.returncode != 0 or not res.stdout.strip():
        return None
    hash_re = re.compile(rf"#{number}(?!\d)")
    branch_re = re.compile(rf"auto-pr/issue-{number}(?!\d)")
    for pr in json.loads(res.stdout):
        body = pr.get("body") or ""
        if hash_re.search(body) or branch_re.search(body):
            return pr["url"]
    return None


def add_label(owner_repo: str, number: int, label: str = TRIED_LABEL) -> None:
    shell.run([
        "gh", "issue", "edit", str(number), "-R", owner_repo,
        "--add-label", label,
    ])


def create_pr(owner_repo: str, head: str, base: str, title: str, body: str) -> str:
    res = shell.run([
        "gh", "pr", "create", "-R", owner_repo,
        "--head", head, "--base", base,
        "--title", title, "--body", body,
    ])
    if res.returncode != 0:
        raise RuntimeError(f"gh pr create 失败: {res.stderr.strip()}")
    # stdout 末行通常是 PR url
    for line in reversed(res.stdout.strip().splitlines()):
        if line.startswith("http"):
            return line.strip()
    raise RuntimeError(f"无法从 gh 输出解析 PR url: {res.stdout!r}")
