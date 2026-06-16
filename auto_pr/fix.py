import json
import os
import re
from auto_pr import shell, github
from auto_pr.models import Repo, FixableItem, ResultRow

_FENCE_RE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL)
_OBJ_RE = re.compile(r"\{.*\}", re.DOTALL)

FIX_PROMPT = """这个仓库有一个 GitHub issue 需要你修复。

issue #{number}: {title}
{body}

请:
1. 修改代码解决该 issue。
2. 自行探测并运行该项目的测试,确保相关测试通过。
3. 不要执行 git commit/push,只把改动留在工作区(脚本会统一提交)。

完成后**只输出一个 JSON 对象**,格式:
{{"success": true/false, "tests_passed": true/false, "test_command": "你跑的测试命令", "summary": "改了什么", "notes": "失败原因或备注"}}
"""


def _extract_json(text: str) -> dict:
    m = _FENCE_RE.search(text)
    if m:
        return json.loads(m.group(1))
    m = _OBJ_RE.search(text)
    if m:
        return json.loads(m.group(0))
    raise ValueError(f"无法解析 Claude 修复报告: {text[:200]!r}")


def _git(repo_path, *args):
    return shell.run(["git", "-C", repo_path, *args])


def fix_issue(repo: Repo, item: FixableItem, work_root: str,
              branch_of: dict, timeout: int, issue=None) -> ResultRow:
    number = item.number
    branch = f"auto-pr/issue-{number}"
    base = branch_of.get(item.depends_on, repo.default_branch) if item.depends_on else repo.default_branch
    wt_path = os.path.join(work_root, f"{repo.name}-issue-{number}")
    title_fallback = f"issue #{number}"

    github.ensure_label(repo.owner_repo)
    status = "failed"
    note = ""
    pr_url = None

    try:
        os.makedirs(work_root, exist_ok=True)
        # 拉取最新,确保 base 是最新的
        _git(repo.path, "fetch", "origin")
        add = _git(repo.path, "worktree", "add", "-b", branch, wt_path, base)
        if add.returncode != 0:
            return ResultRow(repo=repo.name, number=number, title=title_fallback,
                             status="failed", note=f"worktree 创建失败: {add.stderr.strip()}")

        title = issue.title if issue is not None else item.reason
        body = issue.body if issue is not None else ""
        prompt = FIX_PROMPT.format(number=number, title=title, body=body)
        title_fallback = title
        cmd = ["claude", "-p", prompt, "--dangerously-skip-permissions"]
        res = shell.run(cmd, cwd=wt_path, timeout=timeout)
        if res.returncode != 0:
            note = f"claude 修复失败: {res.stderr.strip()}"
        else:
            try:
                report = _extract_json(res.stdout)
            except ValueError as e:
                report = {"success": False, "tests_passed": False, "notes": str(e)}

            if report.get("success") and report.get("tests_passed"):
                _git(wt_path, "add", "-A")
                commit_msg = f"fix: resolve #{number}\n\n{report.get('summary', '')}"
                _git(wt_path, "commit", "-m", commit_msg)
                push = _git(wt_path, "push", "-u", "origin", branch)
                if push.returncode != 0:
                    note = f"push 失败: {push.stderr.strip()}"
                else:
                    body_pr = f"Closes #{number}\n\n{report.get('summary', '')}"
                    if item.depends_on:
                        body_pr += f"\n\n依赖 #{item.depends_on}(基于其分支)。"
                    pr_url = github.create_pr(repo.owner_repo, head=branch,
                                              base=base, title=f"fix: #{number}", body=body_pr)
                    branch_of[number] = branch
                    status = "fixed"
                    note = report.get("summary", "")
            else:
                note = report.get("notes") or "测试未通过"
    except Exception as e:  # noqa: BLE001 — 单 issue 失败不应中断整体
        note = f"异常: {e}"
    finally:
        # 始终清理 worktree(失败/成功都清)
        _git(repo.path, "worktree", "remove", wt_path, "--force")
        github.add_label(repo.owner_repo, number)

    return ResultRow(repo=repo.name, number=number, title=title_fallback,
                     status=status, note=note, pr_url=pr_url)
